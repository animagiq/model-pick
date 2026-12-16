"""Pure catalog normalization and strict candidate filtering."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from model_pick.config import FilterConfig, GroupConfig
from model_pick.domain.models import CatalogModel


def _to_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _has_image_modality(modalities: tuple[str, ...], required: str) -> bool:
    req = required.lower()
    for mod in modalities:
        m = mod.lower()
        if m == req or m.startswith(f"{req}/"):
            return True
    return False


def parse_openrouter_models(
    payload: dict[str, Any],
    provider_id: str = "openrouter",
) -> list[CatalogModel]:
    """Parse OpenRouter-compatible /models JSON into normalized CatalogModel records."""
    models: list[CatalogModel] = []
    for item in payload.get("data") or []:
        upstream_id = str(item.get("id") or "").strip()
        if not upstream_id:
            continue
        arch = item.get("architecture") or {}
        in_mods = tuple(str(x).lower() for x in (arch.get("input_modalities") or ()))
        out_mods = tuple(str(x).lower() for x in (arch.get("output_modalities") or ()))
        params = {str(x).lower() for x in (item.get("supported_parameters") or ())}
        pricing = item.get("pricing") or {}

        models.append(
            CatalogModel(
                full_id=f"{provider_id}/{upstream_id}",
                provider_id=provider_id,
                upstream_id=upstream_id,
                canonical_id=str(item["canonical_slug"]) if item.get("canonical_slug") else None,
                display_name=str(item.get("name") or upstream_id),
                model_type="chat",
                context_window=int(item.get("context_length") or 0),
                input_modalities=in_mods,
                output_modalities=out_mods,
                supports_tools=("tools" in params),
                supports_reasoning=("reasoning" in params or "include_reasoning" in params),
                supports_vision=_has_image_modality(in_mods, "image"),
                prompt_price=_to_float(pricing.get("prompt")),
                completion_price=_to_float(pricing.get("completion")),
            )
        )
    return models


def parse_opencode_zen_models(payload: dict[str, Any]) -> list[CatalogModel]:
    """Parse OpenCode Zen /zen/v1/models JSON into normalized CatalogModel records."""
    models: list[CatalogModel] = []
    for item in payload.get("data") or []:
        upstream_id = str(item.get("id") or "").strip()
        if not upstream_id:
            continue
        mods = item.get("modalities") or {}
        in_mods = tuple(str(x).lower() for x in (mods.get("input") or ()))
        out_mods = tuple(str(x).lower() for x in (mods.get("output") or ()))
        caps = item.get("capabilities") or {}
        tools_supported = bool((caps.get("tools") or {}).get("supported"))
        reasoning_supported = bool((caps.get("reasoning") or {}).get("supported"))
        limit = item.get("limit") or {}
        cost_text = (item.get("cost") or {}).get("text") or {}
        prompt_price = _to_float((cost_text.get("input") or {}).get("price"))
        completion_price = _to_float((cost_text.get("output") or {}).get("price"))
        # Some free endpoints omit explicit numeric cost; keep None unless explicitly 0
        # so pricing filter only admits verified free models.
        model_type = str(item.get("type") or "chat").lower()

        models.append(
            CatalogModel(
                full_id=f"opencode-zen/{upstream_id}",
                provider_id="opencode-zen",
                upstream_id=upstream_id,
                canonical_id=str(item["canonical_id"]) if item.get("canonical_id") else None,
                display_name=str(item.get("name") or upstream_id),
                model_type=model_type,
                context_window=int(limit.get("context") or 0),
                input_modalities=in_mods,
                output_modalities=out_mods,
                supports_tools=tools_supported,
                supports_reasoning=reasoning_supported,
                supports_vision=_has_image_modality(in_mods, "image"),
                prompt_price=prompt_price,
                completion_price=completion_price,
            )
        )
    return models


def is_eligible(model: CatalogModel, cfg: FilterConfig) -> tuple[bool, str | None]:
    """Evaluate all eligibility and exclusion rules against a CatalogModel."""
    if model.upstream_id in cfg.exclude_ids or model.full_id in cfg.exclude_ids:
        return False, "excluded_id"

    lower_id = model.upstream_id.lower()
    for substr in cfg.exclude_id_substrings:
        if substr.lower() in lower_id:
            return False, f"excluded_substring:{substr}"

    if model.model_type.lower() in {t.lower() for t in cfg.exclude_types}:
        return False, f"excluded_type:{model.model_type}"

    if cfg.require_zero_pricing:
        if model.prompt_price != 0.0 or model.completion_price != 0.0:
            return False, "non_zero_pricing"

    req_out = {m.lower() for m in cfg.required_output_modalities}
    actual_out = {m.lower() for m in model.output_modalities}
    if not actual_out or actual_out != req_out:
        return False, "output_modality_mismatch"

    if cfg.required_input_modality:
        if not _has_image_modality(model.input_modalities, cfg.required_input_modality):
            return False, f"missing_{cfg.required_input_modality.lower()}_input"

    for excluded_mod in cfg.exclude_input_modalities:
        if _has_image_modality(model.input_modalities, excluded_mod):
            return False, f"excluded_input_modality:{excluded_mod.lower()}"

    if cfg.require_tools and not model.supports_tools:
        return False, "missing_tools"

    return True, None


def filter_config_for_group(base: FilterConfig, group: GroupConfig) -> FilterConfig:
    """Derive effective FilterConfig for a specific group scope."""
    return replace(
        base,
        required_input_modality=group.required_input_modality,
        exclude_input_modalities=group.exclude_input_modalities,
    )


def filter_candidates(
    models: list[CatalogModel], cfg: FilterConfig
) -> tuple[list[CatalogModel], dict[str, str]]:
    """Return (eligible_models, rejected_reasons_by_full_id)."""
    eligible: list[CatalogModel] = []
    rejected: dict[str, str] = {}
    for model in models:
        ok, reason = is_eligible(model, cfg)
        if ok:
            eligible.append(model)
        else:
            rejected[model.full_id] = reason or "filtered"
    return eligible, rejected
