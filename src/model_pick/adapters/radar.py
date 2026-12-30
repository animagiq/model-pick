"""Adapters for fetching dual-source free-LLM radar catalogs and persisting local state."""

from __future__ import annotations

import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

from model_pick.adapters.http import fetch_text
from model_pick.adapters.storage import atomic_write_json, load_json_if_exists
from model_pick.config import RadarConfig
from model_pick.domain.radar import (
    merge_radar_sources,
    parse_awesome_readme,
    parse_free_llm_provider,
)

_RETRYABLE_STATUSES = (502, 503, 504)


def _default_radar_fetch(url: str, timeout: int) -> str:
    return fetch_text(
        url,
        timeout=timeout,
        retries=2,
        retry_backoff_seconds=0.8,
        retry_http_statuses=_RETRYABLE_STATUSES,
    )


def fetch_radar_catalog(
    cfg: RadarConfig,
    timeout: int = 20,
    text_fetcher: Callable[[str, int], str] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    """Fetch and merge xinrui-z/free-llm + open-free-llm-api/awesome-freellm-apis."""
    fetcher = text_fetcher or _default_radar_fetch
    errors: list[str] = []
    free_llm_entries: list[dict[str, Any]] = []
    awesome_entries: list[dict[str, Any]] = []

    base_url = cfg.free_llm_base_url.rstrip("/")
    try:
        order_raw = json.loads(fetcher(f"{base_url}/_order.json", timeout))
        order_ids = order_raw.get("order") if isinstance(order_raw, dict) else order_raw
        if not isinstance(order_ids, list):
            raise ValueError("unexpected _order.json format")

        def _fetch_one(pid: str) -> dict[str, Any]:
            raw = json.loads(fetcher(f"{base_url}/{pid}.json", timeout))
            if not isinstance(raw, dict):
                raise ValueError(f"{pid}: unexpected JSON payload")
            return parse_free_llm_provider(raw)

        # Keep concurrency low (max_workers=3) to avoid raw.githubusercontent.com 503 max_conn.
        with ThreadPoolExecutor(max_workers=3) as pool:
            fut_map = {
                pool.submit(_fetch_one, str(pid)): str(pid)
                for pid in order_ids
                if str(pid).strip()
            }
            for fut in as_completed(fut_map):
                pid = fut_map[fut]
                try:
                    free_llm_entries.append(fut.result())
                except Exception as exc:
                    errors.append(f"free-llm:{pid}:{exc}")
    except Exception as exc:
        errors.append(f"free-llm:_order:{exc}")

    try:
        md_text = fetcher(cfg.awesome_readme_url, timeout)
        awesome_entries = parse_awesome_readme(md_text)
        if not awesome_entries:
            errors.append("awesome-freellm-apis:no_providers_parsed")
    except Exception as exc:
        errors.append(f"awesome-freellm-apis:{exc}")

    merged = merge_radar_sources(free_llm_entries, awesome_entries)
    return merged, errors


def load_radar_state(path: Path) -> dict[str, Any]:
    """Load persisted radar catalog cache, user card overrides, and single-probe results."""
    raw = load_json_if_exists(path)
    if not isinstance(raw, dict):
        return {
            "schemaVersion": 1,
            "fetchedAt": None,
            "fetchErrors": [],
            "providers": [],
            "userOverrides": {},
            "probeResults": {},
        }
    return {
        "schemaVersion": 1,
        "fetchedAt": raw.get("fetchedAt"),
        "fetchErrors": list(raw.get("fetchErrors") or ()),
        "providers": list(raw.get("providers") or ()),
        "userOverrides": dict(raw.get("userOverrides") or {}),
        "probeResults": dict(raw.get("probeResults") or {}),
    }


def save_radar_state(path: Path, state: dict[str, Any]) -> None:
    """Atomically persist radar state to UTF-8 JSON."""
    payload = {
        "schemaVersion": 1,
        "fetchedAt": state.get("fetchedAt"),
        "fetchErrors": list(state.get("fetchErrors") or ()),
        "providers": list(state.get("providers") or ()),
        "userOverrides": dict(state.get("userOverrides") or {}),
        "probeResults": dict(state.get("probeResults") or {}),
    }
    atomic_write_json(path, payload)
