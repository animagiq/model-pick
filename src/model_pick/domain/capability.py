"""Pure capability-table projection and historical version column merging."""

from __future__ import annotations

import copy
import re
from typing import Any

from model_pick.config import ScoringConfig
from model_pick.domain.models import (
    HysteresisState,
    LeaderboardSnapshot,
    ProbeResult,
    ScoredCandidate,
)
from model_pick.domain.scoring import _normalize_score, _source_weight


def parse_hysteresis_state(previous_table: dict[str, Any] | None) -> HysteresisState:
    """Extract persisted primary hysteresis state from an existing capability table."""
    if not previous_table:
        return HysteresisState()
    raw = previous_table.get("hysteresis") or {}
    return HysteresisState(
        current_head=raw.get("current_head"),
        pending_head=raw.get("pending_head"),
        consecutive_cycles=int(raw.get("consecutive_cycles") or 0),
    )


def parse_hysteresis_by_group(
    previous_table: dict[str, Any] | None,
    group_ids: list[str],
) -> dict[str, HysteresisState]:
    """Extract per-group hysteresis states, migrating legacy top-level hysteresis if needed."""
    out: dict[str, HysteresisState] = {}
    raw_map = (previous_table or {}).get("hysteresis_by_group")
    if isinstance(raw_map, dict):
        for gid in group_ids:
            raw = raw_map.get(gid) or {}
            out[gid] = HysteresisState(
                current_head=raw.get("current_head"),
                pending_head=raw.get("pending_head"),
                consecutive_cycles=int(raw.get("consecutive_cycles") or 0),
            )
        return out

    primary = parse_hysteresis_state(previous_table)
    for idx, gid in enumerate(group_ids):
        out[gid] = primary if idx == 0 else HysteresisState()
    return out


def _is_legacy_daily_aa_col(col_key: str) -> bool:
    return bool(re.match(r"^artificial_analysis@.+@\d{4}-\d{2}-\d{2}$", col_key))


def build_capability_table(
    scored_candidates: list[ScoredCandidate],
    probes: dict[str, ProbeResult],
    snapshots: list[LeaderboardSnapshot],
    next_hysteresis: HysteresisState | dict[str, HysteresisState],
    updated_at: str,
    previous_table: dict[str, Any] | None = None,
    eligible_groups_by_id: dict[str, list[str]] | None = None,
    primary_group_id: str | None = None,
    skip_reasons: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Build capability-table JSON while preserving prior leaderboard version columns."""
    prev_columns = {
        k: v
        for k, v in ((previous_table or {}).get("leaderboard_columns") or {}).items()
        if not _is_legacy_daily_aa_col(k)
    }
    for snap in snapshots:
        if snap.source_id == "lmarena_webdev":
            for existing_key in list(prev_columns.keys()):
                if existing_key.startswith("lmarena_webdev@") and existing_key != snap.column_key:
                    prev_columns.pop(existing_key, None)
        prev_columns[snap.column_key] = {
            "source": snap.source_id,
            "version": snap.version,
            "fetchedAt": snap.fetched_at,
            "entriesCount": len(snap.entries),
            "maxRaw": max((e.raw_score for e in snap.entries), default=0.0),
        }

    prev_models_by_id: dict[str, dict[str, Any]] = {}
    for item in (previous_table or {}).get("models") or ():
        mid = item.get("id")
        if mid:
            prev_models_by_id[mid] = item

    if isinstance(next_hysteresis, HysteresisState):
        hyst_map = {primary_group_id or "free-loop": next_hysteresis}
        primary_hyst = next_hysteresis
    else:
        hyst_map = next_hysteresis
        first_gid = primary_group_id or (next(iter(hyst_map)) if hyst_map else "free-loop")
        primary_hyst = hyst_map.get(first_gid, HysteresisState())

    group_ids = list(hyst_map.keys())
    alive_rank_by_group: dict[str, int] = {gid: 0 for gid in group_ids}
    alive_rank_global = 0
    rows: list[dict[str, Any]] = []

    # 评分相同时，将探活存活的模型排在无效/未存活模型之前，保留原有平分顺序
    ordered_candidates = sorted(
        scored_candidates,
        key=lambda sc: (
            0 if sc.scored else 1,
            -(sc.composite_score or 0.0),
            0 if bool(probes.get(sc.model.full_id) and probes[sc.model.full_id].alive) else 1,
        ),
    )

    for sc in ordered_candidates:
        m = sc.model
        probe = probes.get(m.full_id)
        is_alive = bool(probe and probe.alive)
        eligible_groups = (
            list(eligible_groups_by_id.get(m.full_id, ()))
            if eligible_groups_by_id is not None
            else list(group_ids)
        )
        ranks_by_group: dict[str, int | None] = {gid: None for gid in group_ids}
        if is_alive:
            alive_rank_global += 1
            for gid in eligible_groups:
                if gid in alive_rank_by_group:
                    alive_rank_by_group[gid] += 1
                    ranks_by_group[gid] = alive_rank_by_group[gid]

        current_col_keys = {snap.column_key for snap in snapshots}
        prev_scores = {
            k: v
            for k, v in ((prev_models_by_id.get(m.full_id) or {}).get("scoresByVersion") or {}).items()
            if k in prev_columns and k not in current_col_keys and not _is_legacy_daily_aa_col(k)
        }
        for ms in sc.matched_scores:
            prev_scores[ms.column_key] = {
                "source": ms.source_id,
                "version": ms.version,
                "rawScore": ms.raw_score,
                "normalizedScore": ms.normalized_score,
                "matchedName": ms.matched_name,
                "fetchedAt": ms.fetched_at,
            }

        primary_rank = (
            ranks_by_group.get(primary_group_id)
            if primary_group_id and primary_group_id in ranks_by_group
            else (alive_rank_global if is_alive else None)
        )

        rows.append(
            {
                "id": m.full_id,
                "source": m.provider_id,
                "upstreamId": m.upstream_id,
                "canonicalId": m.canonical_id,
                "displayName": m.display_name,
                "contextWindow": m.context_window,
                "supportsReasoning": m.supports_reasoning,
                "supportsTools": m.supports_tools,
                "supportsVision": m.supports_vision,
                "eligibleGroups": eligible_groups,
                "ranksByGroup": ranks_by_group,
                "probeStatus": {
                    "alive": is_alive,
                    "statusCode": probe.status_code if probe else None,
                    "reason": (
                        probe.reason
                        if probe
                        else (skip_reasons.get(m.full_id, "not_probed") if skip_reasons else "not_probed")
                    ),
                    "probedAt": probe.probed_at if probe else None,
                    "via": probe.via if probe else None,
                },
                "score": sc.composite_score,
                "rank": primary_rank,
                "scoresByVersion": prev_scores,
            }
        )

    return {
        "schemaVersion": 1,
        "updatedAt": updated_at,
        "leaderboard_columns": prev_columns,
        "hysteresis": {
            "current_head": primary_hyst.current_head,
            "pending_head": primary_hyst.pending_head,
            "consecutive_cycles": primary_hyst.consecutive_cycles,
        },
        "hysteresis_by_group": {
            gid: {
                "current_head": st.current_head,
                "pending_head": st.pending_head,
                "consecutive_cycles": st.consecutive_cycles,
            }
            for gid, st in hyst_map.items()
        },
        "models": rows,
    }


def _infer_col_max_raw(col_key: str, meta: dict[str, Any], models: list[dict[str, Any]]) -> float:
    if meta.get("maxRaw") is not None and float(meta["maxRaw"]) > 0:
        return float(meta["maxRaw"])
    inferred = 0.0
    for item in models:
        sv = (item.get("scoresByVersion") or {}).get(col_key)
        if not isinstance(sv, dict):
            continue
        raw = float(sv.get("rawScore") or 0.0)
        norm = float(sv.get("normalizedScore") or 0.0)
        if norm > 0 and raw > 0:
            inferred = max(inferred, raw * 100.0 / norm)
        elif raw > inferred:
            inferred = raw
    return inferred


def apply_manual_scores_to_capability_table(
    cap_table: dict[str, Any],
    manual_scores: dict[str, dict[str, float]],
    scoring_cfg: ScoringConfig,
    updated_at: str,
    primary_group_id: str | None = None,
) -> dict[str, Any]:
    """Apply manual score overrides onto capability_table, recompute composite scores & ranks."""
    table = copy.deepcopy(cap_table)
    cols = table.get("leaderboard_columns") or {}
    models = list(table.get("models") or ())

    # Map each active source_id to its latest column_key
    latest_col_by_source: dict[str, str] = {}
    for ck in sorted(cols.keys()):
        src = str((cols[ck] or {}).get("source") or ck.split("@", 1)[0])
        if _source_weight(src, scoring_cfg) > 0.0:
            latest_col_by_source[src] = ck

    total_enabled_weight = sum(
        _source_weight(src, scoring_cfg) for src in latest_col_by_source
    )
    max_raw_by_col = {
        ck: _infer_col_max_raw(ck, cols.get(ck) or {}, models)
        for ck in latest_col_by_source.values()
    }
    # Ensure maxRaw is at least as large as any manual override
    for mid_overrides in manual_scores.values():
        for src, val in mid_overrides.items():
            ck = latest_col_by_source.get(src)
            if ck and float(val) > max_raw_by_col.get(ck, 0.0):
                max_raw_by_col[ck] = float(val)

    for row in models:
        mid = str(row.get("id") or "")
        overrides = manual_scores.get(mid) or {}
        sv = dict(row.get("scoresByVersion") or {})

        for src, ck in latest_col_by_source.items():
            if src in overrides:
                raw_val = float(overrides[src])
                norm_val = _normalize_score(raw_val, max_raw_by_col[ck], scoring_cfg.normalization)
                meta = cols.get(ck) or {}
                sv[ck] = {
                    "source": src,
                    "version": meta.get("version") or ck.split("@", 1)[-1],
                    "rawScore": raw_val,
                    "normalizedScore": round(norm_val, 4),
                    "matchedName": "manual_override",
                    "fetchedAt": updated_at,
                }
            elif ck in sv and (sv[ck] or {}).get("matchedName") == "manual_override":
                # Cleared manual override: drop synthetic override cell
                sv.pop(ck, None)

        row["scoresByVersion"] = sv
        weighted_sum = 0.0
        matched_weight = 0.0
        any_matched = False
        for src, ck in latest_col_by_source.items():
            cell = sv.get(ck)
            if not isinstance(cell, dict):
                continue
            any_matched = True
            w = _source_weight(src, scoring_cfg)
            raw_val = float(cell.get("rawScore") or 0.0)
            norm_val = _normalize_score(raw_val, max_raw_by_col[ck], scoring_cfg.normalization)
            cell["normalizedScore"] = round(norm_val, 4)
            weighted_sum += w * norm_val
            matched_weight += w

        if any_matched:
            denom = (
                matched_weight
                if scoring_cfg.partial_source_mode == "matched_weight"
                else total_enabled_weight
            )
            row["score"] = round(weighted_sum / denom, 4) if denom > 0 else 0.0
        else:
            row["score"] = None

    models.sort(
        key=lambda r: (
            0 if r.get("score") is not None else 1,
            -(float(r["score"]) if r.get("score") is not None else 0.0),
            0 if bool((r.get("probeStatus") or {}).get("alive")) else 1,
            -int(r.get("contextWindow") or 0),
            0 if r.get("supportsReasoning") else 1,
            0 if r.get("supportsTools") else 1,
            str(r.get("id") or ""),
        )
    )

    hyst_by_group = table.get("hysteresis_by_group") or {}
    group_ids = list(hyst_by_group.keys()) if hyst_by_group else [primary_group_id or "free-loop"]
    alive_rank_by_group: dict[str, int] = {gid: 0 for gid in group_ids}
    alive_rank_global = 0
    for row in models:
        is_alive = bool((row.get("probeStatus") or {}).get("alive"))
        elig = list(row.get("eligibleGroups") or ())
        ranks_by_group: dict[str, int | None] = {gid: None for gid in group_ids}
        if is_alive:
            alive_rank_global += 1
            for gid in elig:
                if gid in alive_rank_by_group:
                    alive_rank_by_group[gid] += 1
                    ranks_by_group[gid] = alive_rank_by_group[gid]
        row["ranksByGroup"] = ranks_by_group
        row["rank"] = (
            ranks_by_group.get(primary_group_id)
            if primary_group_id and primary_group_id in ranks_by_group
            else (alive_rank_global if is_alive else None)
        )

    table["updatedAt"] = updated_at
    table["models"] = models
    return table
