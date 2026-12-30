"""End-to-end maintenance cycle orchestration for one or more model groups."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from model_pick.adapters.catalogs import fetch_all_catalog_models
from model_pick.adapters.leaderboards import (
    fetch_artificial_analysis,
    fetch_lmarena_webdev,
    fetch_terminal_bench,
)
from model_pick.adapters.magpie import probe_candidates, verify_groups_online
from model_pick.adapters.manual_order import ManualOrderStore
from model_pick.adapters.storage import (
    atomic_update_providers_groups,
    atomic_write_json,
    extract_group_members,
    load_json_if_exists,
    load_manual_scores,
    resolve_path,
)
from model_pick.config import AppConfig, GroupConfig
from model_pick.domain.capability import (
    build_capability_table,
    parse_hysteresis_by_group,
)
from model_pick.domain.filter import filter_candidates, filter_config_for_group
from model_pick.domain.models import CatalogModel, HysteresisState, LeaderboardSnapshot
from model_pick.domain.reconcile import reconcile_members
from model_pick.domain.scoring import score_and_rank

EventCallback = Callable[[str, dict[str, Any]], None]


@dataclass(frozen=True)
class CycleReport:
    timestamp: str
    discovered_count: int
    candidate_count: int
    alive_count: int
    desired_head: str | None
    desired_members: list[str]
    written: bool
    dry_run: bool
    backup_path: str | None
    capability_table_path: str
    post_verify_online: bool | None
    failures: list[str] = field(default_factory=list)
    current_members: list[str] = field(default_factory=list)
    provider_ticks_to_add: dict[str, list[str]] = field(default_factory=dict)
    head_changed: bool = False
    reconcile_changed: bool = False
    trigger_source: str = "cli"
    coalesced: bool = False
    manual_order_locked: bool = False
    groups: dict[str, dict[str, Any]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _emit(cb: EventCallback | None, event_type: str, data: dict[str, Any]) -> None:
    if cb is not None:
        cb(event_type, data)


def _merge_provider_ticks(
    plans: dict[str, dict[str, tuple[str, ...]]],
) -> dict[str, tuple[str, ...]]:
    merged: dict[str, list[str]] = {}
    seen: dict[str, set[str]] = {}
    for tick_map in plans.values():
        for pid, mids in tick_map.items():
            bucket = merged.setdefault(pid, [])
            bucket_seen = seen.setdefault(pid, set())
            for mid in mids:
                if mid not in bucket_seen:
                    bucket.append(mid)
                    bucket_seen.add(mid)
    return {pid: tuple(mids) for pid, mids in merged.items()}


def run_once(
    cfg: AppConfig,
    dry_run: bool = False,
    trigger_source: str = "cli",
    on_event: EventCallback | None = None,
) -> CycleReport:
    """Execute one shared discovery -> score -> probe pass and reconcile all enabled groups."""
    now = _utc_now_iso()
    failures: list[str] = []
    _emit(on_event, "cycle_started", {"timestamp": now, "dry_run": dry_run, "source": trigger_source})

    enabled_groups: list[GroupConfig] = [g for g in cfg.groups if g.enabled]
    if not enabled_groups:
        raise ValueError("No enabled target groups configured")
    group_ids = [g.id for g in enabled_groups]
    primary_gid = (
        cfg.magpie.group_id if cfg.magpie.group_id in group_ids else enabled_groups[0].id
    )

    providers_path = resolve_path(cfg.magpie.providers_path)
    cap_path = resolve_path(cfg.storage.capability_table_path)
    backup_dir = resolve_path(cfg.storage.backup_dir)
    manual_store = ManualOrderStore(resolve_path(cfg.storage.manual_order_db_path))

    providers_data = load_json_if_exists(providers_path)
    if providers_data is None:
        raise FileNotFoundError(f"providers.json not found: {providers_path}")

    current_members_by_group: dict[str, list[str]] = {
        gid: extract_group_members(providers_data, gid) for gid in group_ids
    }
    previous_table = load_json_if_exists(cap_path)
    prev_hysteresis_by_group = parse_hysteresis_by_group(previous_table, group_ids)
    manual_orders = {gid: manual_store.load(gid) for gid in group_ids}

    # 1. Discovery + 2. Per-group filtering (union of unique candidates)
    _emit(
        on_event,
        "stage",
        {"stage": "discovery", "message": "Fetching OpenRouter, OpenCode Zen & Kilo catalogs"},
    )
    raw_models, disc_errors = fetch_all_catalog_models(cfg.discovery)
    failures.extend(disc_errors)

    union_by_id: dict[str, CatalogModel] = {}
    eligible_groups_by_id: dict[str, list[str]] = {}
    eligible_count_by_group: dict[str, int] = {}

    for grp in enabled_groups:
        grp_filter = filter_config_for_group(cfg.filter, grp)
        grp_eligible, _ = filter_candidates(raw_models, grp_filter)
        eligible_count_by_group[grp.id] = len(grp_eligible)
        for m in grp_eligible:
            union_by_id.setdefault(m.full_id, m)
            eligible_groups_by_id.setdefault(m.full_id, []).append(grp.id)

    union_candidates = list(union_by_id.values())
    _emit(
        on_event,
        "discovery_done",
        {
            "discovered_count": len(raw_models),
            "candidate_count": len(union_candidates),
            "by_group": eligible_count_by_group,
            "errors": disc_errors,
        },
    )

    # 3. Leaderboard snapshots + scoring (shared across all groups)
    _emit(on_event, "stage", {"stage": "leaderboards", "message": "Fetching public leaderboards"})
    snapshots: list[LeaderboardSnapshot] = []
    lb_tasks: list[tuple[str, Callable[[], LeaderboardSnapshot]]] = []
    if cfg.scoring.terminal_bench.enabled:
        lb_tasks.append(
            (
                "terminal_bench",
                lambda: fetch_terminal_bench(
                    cfg.scoring.terminal_bench,
                    fetched_at=now,
                    timeout=cfg.discovery.request_timeout_seconds,
                ),
            )
        )
    if cfg.scoring.lmarena_webdev.enabled:
        lb_tasks.append(
            (
                "lmarena_webdev",
                lambda: fetch_lmarena_webdev(
                    cfg.scoring.lmarena_webdev,
                    fetched_at=now,
                    timeout=cfg.discovery.request_timeout_seconds,
                ),
            )
        )
    if cfg.scoring.artificial_analysis.enabled:
        lb_tasks.append(
            (
                "artificial_analysis",
                lambda: fetch_artificial_analysis(
                    cfg.scoring.artificial_analysis,
                    fetched_at=now,
                    timeout=cfg.discovery.request_timeout_seconds,
                ),
            )
        )

    if lb_tasks:
        with ThreadPoolExecutor(max_workers=len(lb_tasks)) as pool:
            fut_map = {pool.submit(fn): name for name, fn in lb_tasks}
            for fut in as_completed(fut_map):
                src_name = fut_map[fut]
                try:
                    snap = fut.result()
                    snapshots.append(snap)
                    _emit(
                        on_event,
                        "leaderboard_done",
                        {"source": src_name, "version": snap.version, "entries": len(snap.entries)},
                    )
                except Exception as exc:
                    failures.append(f"leaderboard:{src_name}:{exc}")
                    _emit(on_event, "leaderboard_done", {"source": src_name, "error": str(exc)})

    manual_scores = load_manual_scores(resolve_path(cfg.storage.manual_scores_path))

    scored = score_and_rank(union_candidates, snapshots, cfg.scoring, manual_scores=manual_scores)

    skip_reasons: dict[str, str] = {}
    if cfg.scoring.require_scored:
        probe_targets = [sc.model for sc in scored if sc.scored]
        for sc in scored:
            if not sc.scored:
                skip_reasons[sc.model.full_id] = "skipped_unscored"
                eligible_groups_by_id[sc.model.full_id] = []
        eligible_count_by_group = {
            gid: sum(1 for gids in eligible_groups_by_id.values() if gid in gids)
            for gid in group_ids
        }
    else:
        probe_targets = [sc.model for sc in scored]

    # 4. Single shared liveness probe across eligible scored candidates
    _emit(on_event, "stage", {"stage": "probe", "message": f"Probing {len(probe_targets)} candidates"})
    probes = probe_candidates(
        probe_targets,
        magpie_base_url=cfg.magpie.base_url,
        providers_data=providers_data,
        probe_cfg=cfg.probe,
        sync_provider_models=cfg.reconciliation.sync_provider_models,
        probed_at=now,
        upstream_proxy=cfg.probe.upstream_proxy_url,
    )
    for full_id, pr in probes.items():
        _emit(
            on_event,
            "probe_result",
            {"id": full_id, "alive": pr.alive, "status_code": pr.status_code, "reason": pr.reason, "via": pr.via},
        )
        if not pr.alive:
            failures.append(f"probe:{full_id}:{pr.reason}")

    ranked_alive_all = [
        sc.model.full_id for sc in scored if probes.get(sc.model.full_id) and probes[sc.model.full_id].alive
    ]

    # 5. Per-group reconciliation & hysteresis
    plans: dict[str, Any] = {}
    next_hysteresis_by_group: dict[str, HysteresisState] = {}
    group_updates_to_write: dict[str, tuple[str, ...]] = {}
    tick_maps_by_group: dict[str, dict[str, tuple[str, ...]]] = {}
    group_summaries: dict[str, dict[str, Any]] = {}

    for grp in enabled_groups:
        gid = grp.id
        grp_alive_ids = [
            mid for mid in ranked_alive_all if gid in eligible_groups_by_id.get(mid, ())
        ]
        if not grp_alive_ids:
            failures.append(f"reconcile:{gid}:no_alive_candidates_preserving_current_members")

        plan = reconcile_members(
            ranked_alive_ids=grp_alive_ids,
            current_members=current_members_by_group[gid],
            prev_hysteresis=prev_hysteresis_by_group[gid],
            hysteresis_cycles=cfg.reconciliation.head_hysteresis_cycles,
            providers_data=providers_data,
            sync_provider_models=cfg.reconciliation.sync_provider_models,
            manual_order=manual_orders[gid],
        )
        plans[gid] = plan
        next_hysteresis_by_group[gid] = plan.next_hysteresis
        if list(plan.desired_members) != current_members_by_group[gid]:
            group_updates_to_write[gid] = plan.desired_members
        if plan.provider_ticks_to_add:
            tick_maps_by_group[gid] = plan.provider_ticks_to_add

        desired_g = list(plan.desired_members)
        group_summaries[gid] = {
            "id": gid,
            "label": grp.label,
            "candidateCount": eligible_count_by_group[gid],
            "aliveCount": len(grp_alive_ids),
            "currentMembers": current_members_by_group[gid],
            "desiredHead": desired_g[0] if desired_g else None,
            "desiredMembers": desired_g,
            "headChanged": plan.head_changed,
            "changed": plan.changed,
            "manualOrderLocked": bool(
                plan.next_manual_order.locked if plan.next_manual_order else manual_orders[gid].locked
            ),
            "providerTicksToAdd": {k: list(v) for k, v in plan.provider_ticks_to_add.items()},
        }

    merged_ticks = _merge_provider_ticks(tick_maps_by_group)
    any_providers_write = bool(group_updates_to_write) or bool(merged_ticks)

    # 6. Shared capability table + single atomic providers.json update
    # 本轮所有目录源均未发现模型时，保留已有有效能力表不被空列表覆盖
    preserve_prev_cap_table = (
        len(raw_models) == 0
        and isinstance(previous_table, dict)
        and bool(previous_table.get("models"))
    )
    if preserve_prev_cap_table:
        failures.append("capability_table:discovery_empty_preserving_previous")

    cap_table = (
        previous_table
        if preserve_prev_cap_table
        else build_capability_table(
            scored_candidates=scored,
            probes=probes,
            snapshots=snapshots,
            next_hysteresis=next_hysteresis_by_group,
            updated_at=now,
            previous_table=previous_table,
            eligible_groups_by_id=eligible_groups_by_id,
            primary_group_id=primary_gid,
            skip_reasons=skip_reasons,
        )
    )

    written = False
    backup_path_str: str | None = None
    post_verify_online: bool | None = None

    if not dry_run:
        if not preserve_prev_cap_table:
            atomic_write_json(cap_path, cap_table)
        for gid, plan in plans.items():
            if plan.next_manual_order is not None and plan.next_manual_order != manual_orders[gid]:
                manual_store.save(gid, plan.next_manual_order, updated_at=now)
        if any_providers_write:
            backup_path = atomic_update_providers_groups(
                providers_path=providers_path,
                backup_dir=backup_dir,
                group_members_by_id=group_updates_to_write,
                provider_ticks_to_add=merged_ticks,
            )
            written = True
            backup_path_str = str(backup_path)
            online, verify_msg = verify_groups_online(cfg.magpie.base_url, group_ids)
            post_verify_online = online
            if not online:
                failures.append(verify_msg)

    primary_summary = group_summaries[primary_gid]
    report = CycleReport(
        timestamp=now,
        discovered_count=len(raw_models),
        candidate_count=len(union_candidates),
        alive_count=len(ranked_alive_all),
        desired_head=primary_summary["desiredHead"],
        desired_members=primary_summary["desiredMembers"],
        written=written,
        dry_run=dry_run,
        backup_path=backup_path_str,
        capability_table_path=str(cap_path),
        post_verify_online=post_verify_online,
        failures=failures,
        current_members=primary_summary["currentMembers"],
        provider_ticks_to_add={k: list(v) for k, v in merged_ticks.items()},
        head_changed=primary_summary["headChanged"],
        reconcile_changed=any_providers_write,
        trigger_source=trigger_source,
        coalesced=False,
        manual_order_locked=primary_summary["manualOrderLocked"],
        groups=group_summaries,
    )
    _emit(on_event, "cycle_finished", report.to_dict())
    return report
