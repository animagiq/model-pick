"""Catalog discovery adapters for OpenRouter and OpenCode Zen."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from model_pick.adapters.http import fetch_json
from model_pick.config import DiscoveryConfig
from model_pick.domain.filter import parse_opencode_zen_models, parse_openrouter_models
from model_pick.domain.models import CatalogModel


def fetch_all_catalog_models(
    cfg: DiscoveryConfig,
    json_fetcher: Callable[[str, int], Any] = fetch_json,
) -> tuple[list[CatalogModel], list[str]]:
    """Fetch catalogs from OpenRouter, OpenCode Zen, and optional Kilo Gateway."""
    models: list[CatalogModel] = []
    errors: list[str] = []

    sources: list[tuple[str, str, Callable[[dict[str, Any]], list[CatalogModel]]]] = [
        ("openrouter", cfg.openrouter_models_url, parse_openrouter_models),
        ("opencode-zen", cfg.opencode_zen_models_url, parse_opencode_zen_models),
    ]
    if cfg.kilo_enabled:
        sources.append(
            (
                cfg.kilo_provider_id,
                cfg.kilo_models_url,
                lambda p: parse_openrouter_models(p, provider_id=cfg.kilo_provider_id),
            )
        )
    for name, url, parser in sources:
        try:
            payload = json_fetcher(url, cfg.request_timeout_seconds)
            if not isinstance(payload, dict):
                errors.append(f"catalog:{name}:unexpected_payload_type")
                continue
            models.extend(parser(payload))
        except Exception as exc:
            errors.append(f"catalog:{name}:{exc}")

    return models, errors
