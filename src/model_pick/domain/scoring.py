"""Pure configurable leaderboard scoring and ranking."""

from __future__ import annotations

from model_pick.config import ScoringConfig
from model_pick.domain.models import (
    CatalogModel,
    LeaderboardEntry,
    LeaderboardSnapshot,
    MatchedSourceScore,
    ScoredCandidate,
)
from model_pick.domain.normalize import candidate_match_keys


def _source_weight(source_id: str, cfg: ScoringConfig) -> float:
    sources = {
        "terminal_bench": cfg.terminal_bench,
        "lmarena_webdev": cfg.lmarena_webdev,
        "artificial_analysis": cfg.artificial_analysis,
    }
    src = sources.get(source_id)
    if src is not None and src.enabled:
        return src.weight
    return 0.0


def _normalize_score(raw: float, max_raw: float, mode: str) -> float:
    if mode == "raw":
        return raw
    if max_raw <= 0.0:
        return 0.0
    return (raw / max_raw) * 100.0


def _build_lookup(snapshot: LeaderboardSnapshot) -> tuple[dict[str, LeaderboardEntry], float]:
    """Build exact normalized-name -> best entry lookup and snapshot max score."""
    by_norm: dict[str, LeaderboardEntry] = {}
    max_raw = 0.0
    for entry in snapshot.entries:
        if entry.raw_score > max_raw:
            max_raw = entry.raw_score
        if not entry.normalized_name:
            continue
        prev = by_norm.get(entry.normalized_name)
        if prev is None or entry.raw_score > prev.raw_score:
            by_norm[entry.normalized_name] = entry
    return by_norm, max_raw


def _tiebreaker_key(model: CatalogModel, tiebreakers: tuple[str, ...]) -> tuple[int, ...]:
    values: list[int] = []
    for field_name in tiebreakers:
        if field_name == "context_window":
            values.append(-model.context_window)
        elif field_name == "supports_reasoning":
            values.append(0 if model.supports_reasoning else 1)
        elif field_name == "supports_tools":
            values.append(0 if model.supports_tools else 1)
    return tuple(values)


def score_and_rank(
    candidates: list[CatalogModel],
    snapshots: list[LeaderboardSnapshot],
    cfg: ScoringConfig,
    manual_scores: dict[str, dict[str, float]] | None = None,
) -> list[ScoredCandidate]:
    """Match candidates strictly against snapshots (plus optional manual overrides), score, and sort."""
    active_snapshots = [s for s in snapshots if _source_weight(s.source_id, cfg) > 0.0]
    lookups = []
    for snap in active_snapshots:
        by_norm, max_raw = _build_lookup(snap)
        override_max = max(
            (
                float(src_map[snap.source_id])
                for m in candidates
                for src_map in [(manual_scores or {}).get(m.full_id) or {}]
                if snap.source_id in src_map
            ),
            default=0.0,
        )
        lookups.append((snap, _source_weight(snap.source_id, cfg), by_norm, max(max_raw, override_max)))
    total_enabled_weight = sum(weight for _, weight, _, _ in lookups)

    scored_list: list[ScoredCandidate] = []
    for model in candidates:
        keys = candidate_match_keys(model)
        model_overrides = (manual_scores or {}).get(model.full_id) or {}
        matched: list[MatchedSourceScore] = []
        weighted_sum = 0.0
        matched_weight = 0.0

        for snap, weight, by_norm, max_raw in lookups:
            override_val = model_overrides.get(snap.source_id)
            if override_val is not None:
                raw_score = float(override_val)
                norm_score = _normalize_score(raw_score, max_raw, cfg.normalization)
                matched.append(
                    MatchedSourceScore(
                        source_id=snap.source_id,
                        version=snap.version,
                        column_key=snap.column_key,
                        raw_score=raw_score,
                        normalized_score=round(norm_score, 4),
                        matched_name="manual_override",
                        fetched_at=snap.fetched_at,
                    )
                )
                weighted_sum += weight * norm_score
                matched_weight += weight
                continue

            hit: LeaderboardEntry | None = None
            for key in keys:
                if key in by_norm:
                    hit = by_norm[key]
                    break
            if hit is None:
                continue
            norm_score = _normalize_score(hit.raw_score, max_raw, cfg.normalization)
            matched.append(
                MatchedSourceScore(
                    source_id=snap.source_id,
                    version=snap.version,
                    column_key=snap.column_key,
                    raw_score=hit.raw_score,
                    normalized_score=round(norm_score, 4),
                    matched_name=hit.model_name,
                    fetched_at=snap.fetched_at,
                )
            )
            weighted_sum += weight * norm_score
            matched_weight += weight

        if matched:
            denom = (
                matched_weight
                if cfg.partial_source_mode == "matched_weight"
                else total_enabled_weight
            )
            composite = round(weighted_sum / denom, 4) if denom > 0 else 0.0
            scored_list.append(
                ScoredCandidate(
                    model=model,
                    composite_score=composite,
                    scored=True,
                    matched_scores=tuple(matched),
                )
            )
        else:
            scored_list.append(
                ScoredCandidate(
                    model=model,
                    composite_score=None,
                    scored=False,
                    matched_scores=(),
                )
            )

    scored_list.sort(
        key=lambda sc: (
            0 if sc.scored else 1,
            -(sc.composite_score or 0.0),
            _tiebreaker_key(sc.model, cfg.unscored_tiebreakers),
            sc.model.full_id,
        )
    )
    return scored_list
