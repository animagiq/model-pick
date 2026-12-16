"""Adapters for reading magpie routing logs and fetching/storing official vendor pricing."""

from __future__ import annotations

import gzip
import html as html_lib
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from model_pick.adapters.leaderboards import fetch_text
from model_pick.adapters.storage import atomic_write_json, load_json_if_exists
from model_pick.domain.usage import OfficialPriceRule

_DATE_FILE_RE = re.compile(r"^(\d{4}-\d{2}-\d{2})\.jsonl(?:\.gz)?$")
_NUM_YUAN_RE = re.compile(r"(\d+(?:\.\d+)?)\s*元")


def list_available_usage_dates(routing_dir: Path) -> list[str]:
    """Return sorted descending YYYY-MM-DD dates found in magpie routing directory."""
    if not routing_dir.exists() or not routing_dir.is_dir():
        return []
    dates: set[str] = set()
    for entry in routing_dir.iterdir():
        if not entry.is_file():
            continue
        m = _DATE_FILE_RE.match(entry.name)
        if m:
            dates.add(m.group(1))
    return sorted(dates, reverse=True)


def load_routing_usage_records(routing_dir: Path, date_str: str) -> list[dict[str, Any]]:
    """Read routing records for a specific YYYY-MM-DD date from .jsonl or .jsonl.gz."""
    plain = routing_dir / f"{date_str}.jsonl"
    gz = routing_dir / f"{date_str}.jsonl.gz"

    lines_iter = None
    if plain.exists():
        lines_iter = plain.open("r", encoding="utf-8", errors="replace")
    elif gz.exists():
        lines_iter = gzip.open(gz, "rt", encoding="utf-8", errors="replace")
    else:
        return []

    records: list[dict[str, Any]] = []
    with lines_iter as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            try:
                obj = json.loads(s)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict) and obj.get("usage"):
                records.append(obj)
    return records


def parse_deepseek_pricing_html(html_text: str) -> list[OfficialPriceRule]:
    """Parse DeepSeek public pricing docs HTML into OfficialPriceRule items."""
    text = re.sub(r"<[^>]+>", " ", html_text)
    text = html_lib.unescape(text)
    text = re.sub(r"\s+", " ", text)

    # Locate the pricing section with 2 models (deepseek-flash, deepseek-v4-pro)
    m_hit_off = re.search(
        r"百万\s*tokens\s*输入\s*（?缓存命中）?\s*空闲时段\s*(\d+(?:\.\d+)?)\s*元\s*(\d+(?:\.\d+)?)\s*元",
        text,
    )
    m_hit_pk = re.search(
        r"缓存命中.*?高峰时段\s*(\d+(?:\.\d+)?)\s*元\s*(\d+(?:\.\d+)?)\s*元",
        text,
    )
    m_miss_off = re.search(
        r"缓存未命中.*?空闲时段\s*(\d+(?:\.\d+)?)\s*元\s*(\d+(?:\.\d+)?)\s*元",
        text,
    )
    m_miss_pk = re.search(
        r"缓存未命中.*?高峰时段\s*(\d+(?:\.\d+)?)\s*元\s*(\d+(?:\.\d+)?)\s*元",
        text,
    )
    m_out_off = re.search(
        r"百万\s*tokens\s*输出\s*空闲时段\s*(\d+(?:\.\d+)?)\s*元\s*(\d+(?:\.\d+)?)\s*元",
        text,
    )
    m_out_pk = re.search(
        r"百万\s*tokens\s*输出.*?高峰时段\s*(\d+(?:\.\d+)?)\s*元\s*(\d+(?:\.\d+)?)\s*元",
        text,
    )

    if not all([m_hit_off, m_hit_pk, m_miss_off, m_miss_pk, m_out_off, m_out_pk]):
        raise ValueError("deepseek_pricing:unable_to_parse_price_table")

    flash_rule = OfficialPriceRule(
        canonical_key="deepseek-v4-1-flash",
        display_name="DeepSeek-V4.1-Flash (deepseek-flash)",
        vendor="DeepSeek",
        currency="CNY",
        input_per_1m=float(m_miss_pk.group(1)),
        cache_read_per_1m=float(m_hit_pk.group(1)),
        output_per_1m=float(m_out_pk.group(1)),
        offpeak_input_per_1m=float(m_miss_off.group(1)),
        offpeak_cache_read_per_1m=float(m_hit_off.group(1)),
        offpeak_output_per_1m=float(m_out_off.group(1)),
        time_schedule="deepseek_peak_bj",
        is_free=False,
        source="deepseek_official",
    )
    pro_rule = OfficialPriceRule(
        canonical_key="deepseek-v4-pro",
        display_name="DeepSeek-V4-Pro",
        vendor="DeepSeek",
        currency="CNY",
        input_per_1m=float(m_miss_pk.group(2)),
        cache_read_per_1m=float(m_hit_pk.group(2)),
        output_per_1m=float(m_out_pk.group(2)),
        offpeak_input_per_1m=float(m_miss_off.group(2)),
        offpeak_cache_read_per_1m=float(m_hit_off.group(2)),
        offpeak_output_per_1m=float(m_out_off.group(2)),
        time_schedule="deepseek_peak_bj",
        is_free=False,
        source="deepseek_official",
    )
    return [flash_rule, pro_rule]


def fetch_deepseek_official_pricing(
    url: str,
    timeout: int = 20,
    text_fetcher: Callable[[str, int], str] = fetch_text,
) -> list[OfficialPriceRule]:
    """Fetch and parse DeepSeek's public unauthenticated pricing page."""
    html_text = text_fetcher(url, timeout)
    return parse_deepseek_pricing_html(html_text)


def load_pricing_store(path: Path) -> tuple[dict[str, OfficialPriceRule], str | None, float | None]:
    """Load persisted official pricing rules, last refresh timestamp, and optional usd_to_cny."""
    raw = load_json_if_exists(path)
    if not isinstance(raw, dict):
        return {}, None, None
    rules: dict[str, OfficialPriceRule] = {}
    for item in raw.get("rules") or ():
        if not isinstance(item, dict):
            continue
        try:
            rule = OfficialPriceRule.from_dict(item)
            rules[rule.canonical_key] = rule
        except ValueError:
            continue
    updated_at = str(raw["updatedAt"]) if raw.get("updatedAt") else None
    fx = float(raw["usdToCny"]) if raw.get("usdToCny") is not None else None
    return rules, updated_at, fx


def save_pricing_store(
    path: Path,
    rules: dict[str, OfficialPriceRule],
    updated_at: str,
    usd_to_cny: float,
) -> None:
    """Atomically persist official pricing rules and FX rate to UTF-8 JSON."""
    payload = {
        "schemaVersion": 1,
        "updatedAt": updated_at,
        "usdToCny": usd_to_cny,
        "rules": [rules[k].to_dict() for k in sorted(rules)],
    }
    atomic_write_json(path, payload)
