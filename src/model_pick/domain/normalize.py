"""Pure deterministic model-name normalization and strict equality matching."""

from __future__ import annotations

import re

from model_pick.domain.models import CatalogModel

_TRAILING_FREE_RE = re.compile(
    r"(?:\s*\(free\)|(?:\s+|[:\-/])free|[:\-/](?:tee|batch))$", re.IGNORECASE
)
_LEADING_VENDOR_RE = re.compile(r"^~?[a-z0-9._-]+/")
_LEADING_DISPLAY_VENDOR_RE = re.compile(r"^[a-z0-9 ._-]+:\s+", re.IGNORECASE)
_SEP_RE = re.compile(r"[^a-z0-9]+")


def normalize_model_name(raw: str) -> str:
    """Deterministically normalize a model name for exact cross-source matching.

    Strips free/routing suffixes, collapses case and separators to hyphens,
    and performs zero fuzzy guessing.
    """
    text = raw.strip()
    if not text:
        return ""
    text = text.lstrip("~")
    if "/" in text:
        text = _LEADING_VENDOR_RE.sub("", text)
    elif ": " in text:
        text = _LEADING_DISPLAY_VENDOR_RE.sub("", text)

    # Strip trailing free/routing tags iteratively (e.g. ":free", "-free", "(free)")
    while True:
        updated = _TRAILING_FREE_RE.sub("", text).strip()
        if updated == text:
            break
        text = updated

    return _SEP_RE.sub("-", text.lower()).strip("-")


def candidate_match_keys(model: CatalogModel) -> tuple[str, ...]:
    """Return ordered, deduplicated deterministic match keys for a catalog model."""
    candidates = [model.upstream_id]
    if model.canonical_id:
        candidates.append(model.canonical_id)
    if model.display_name:
        candidates.append(model.display_name)

    seen: set[str] = set()
    keys: list[str] = []
    for raw in candidates:
        norm = normalize_model_name(raw)
        if norm and norm not in seen:
            seen.add(norm)
            keys.append(norm)
    return tuple(keys)
