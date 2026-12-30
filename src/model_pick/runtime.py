"""Single-owner runtime coordinator for Control Plane & background scheduler."""

from __future__ import annotations

import queue
import threading
import time
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from model_pick.adapters.leaderboards import (
    fetch_artificial_analysis,
    fetch_lmarena_webdev,
    fetch_terminal_bench,
)
from model_pick.adapters.magpie import (
    probe_candidates,
    probe_upstream_direct,
    verify_group_online,
    verify_groups_online,
)
from model_pick.adapters.manual_order import ManualOrderStore
from model_pick.adapters.radar import (
    fetch_radar_catalog,
    load_radar_state,
    save_radar_state,
)
from model_pick.adapters.storage import (
    advisory_file_lock,
    atomic_restore_providers_backup,
    atomic_remove_provider,
    atomic_update_providers_groups,
    atomic_update_providers_json,
    atomic_upsert_provider,
    atomic_write_json,
    atomic_write_text,
    compute_file_etag,
    extract_group_members,
    extract_provider_models,
    list_provider_backups,
    load_json_if_exists,
    load_manual_scores,
    resolve_path,
    save_manual_scores,
)
from model_pick.adapters.usage import (
    fetch_deepseek_official_pricing,
    list_available_usage_dates,
    load_pricing_store,
    load_routing_usage_records,
    save_pricing_store,
)
from model_pick.domain.radar import (
    annotate_radar_with_local_state,
    canonical_provider_id,
    radar_model_to_catalog_model,
)
from model_pick.domain.scoring import score_and_rank
from model_pick.domain.usage import OfficialPriceRule, aggregate_daily_usage
from model_pick.config import (
    AppConfig,
    parse_config_dict,
    render_config_toml,
    resolve_active_config_path,
)
from model_pick.domain.capability import (
    apply_manual_scores_to_capability_table,
    parse_hysteresis_by_group,
)
from model_pick.domain.models import LeaderboardSnapshot, ManualOrderState
from model_pick.pipeline import CycleReport, run_once


class ConflictError(Exception):
    """Raised when optimistic concurrency (If-Match) or in-flight mode conflicts."""


class DebounceError(Exception):
    """Raised when manual live trigger is within cooldown window."""

    def __init__(self, message: str, remaining_seconds: float) -> None:
        super().__init__(message)
        self.remaining_seconds = remaining_seconds


class ControlPlaneCoordinator:
    """Owns scheduler lifecycle, single-writer lock, singleflight, SSE, and config/rollback."""

    def __init__(
        self,
        cfg: AppConfig,
        config_path: Path | None = None,
        runner: Callable[..., CycleReport] = run_once,
        verify_fn: Callable[[str, Any], tuple[bool, str]] = verify_groups_online,
    ) -> None:
        self._cfg = cfg
        self._config_path = resolve_active_config_path(config_path)
        self._runner = runner
        self._verify_fn = verify_fn

        self._state_lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._wake_event = threading.Event()
        self._stop_event = threading.Event()
        self._scheduler_thread: threading.Thread | None = None

        self._inflight_future: Future[CycleReport] | None = None
        self._inflight_dry_run: bool | None = None
        self._last_manual_live_mono: float | None = None
        self._last_run_mono: float | None = None
        self._last_run_at: str | None = None
        self._next_run_at: str | None = None
        self._last_report: CycleReport | None = None
        self._lb_cache: tuple[float, list[LeaderboardSnapshot]] | None = None

        self._events_lock = threading.Lock()
        self._recent_events: deque[dict[str, Any]] = deque(maxlen=120)
        self._subscribers: set[queue.Queue[dict[str, Any]]] = set()

    @property
    def config(self) -> AppConfig:
        with self._state_lock:
            return self._cfg

    @property
    def config_path(self) -> Path:
        return self._config_path

    def _lock_file_path(self, cfg: AppConfig) -> Path:
        cap_path = resolve_path(cfg.storage.capability_table_path)
        return cap_path.parent / ".model-pick.write.lock"

    def publish_event(self, event_type: str, data: dict[str, Any]) -> None:
        payload = {"event": event_type, "data": data}
        with self._events_lock:
            self._recent_events.append(payload)
            subs = list(self._subscribers)
        for q in subs:
            try:
                q.put_nowait(payload)
            except queue.Full:
                pass

    def subscribe_sse(self) -> tuple[queue.Queue[dict[str, Any]], list[dict[str, Any]]]:
        q: queue.Queue[dict[str, Any]] = queue.Queue(maxsize=128)
        with self._events_lock:
            history = list(self._recent_events)
            self._subscribers.add(q)
        return q, history

    def unsubscribe_sse(self, q: queue.Queue[dict[str, Any]]) -> None:
        with self._events_lock:
            self._subscribers.discard(q)

    def _update_next_run_timestamp(self, remaining_seconds: float) -> None:
        next_ts = (
            datetime.fromtimestamp(time.time() + max(0.0, remaining_seconds), tz=timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
        with self._state_lock:
            self._next_run_at = next_ts

    def _manual_cooldown_remaining_unlocked(self, cfg: AppConfig) -> float:
        if self._last_manual_live_mono is None or cfg.web.manual_cooldown_seconds <= 0:
            return 0.0
        elapsed = time.monotonic() - self._last_manual_live_mono
        return max(0.0, cfg.web.manual_cooldown_seconds - elapsed)

    def _manual_cooldown_remaining(self, cfg: AppConfig) -> float:
        with self._state_lock:
            return self._manual_cooldown_remaining_unlocked(cfg)

    def trigger_cycle(
        self,
        dry_run: bool = False,
        trigger_source: str = "web_manual",
    ) -> CycleReport:
        """Execute or coalesce onto an in-flight cycle with singleflight and single-writer safety."""
        with self._state_lock:
            cfg = self._cfg
            existing = self._inflight_future
            existing_mode = self._inflight_dry_run
            if existing is not None and not existing.done():
                if existing_mode == dry_run:
                    fut = existing
                    coalesced = True
                else:
                    raise ConflictError(
                        "Another cycle with a different mode is currently running; please wait."
                    )
            else:
                if not dry_run and trigger_source.startswith("web"):
                    rem = self._manual_cooldown_remaining_unlocked(cfg)
                    if rem > 0.0:
                        raise DebounceError(
                            f"Manual reconcile cooldown active ({int(rem) + 1}s remaining).",
                            remaining_seconds=rem,
                        )
                fut = Future()
                self._inflight_future = fut
                self._inflight_dry_run = dry_run
                coalesced = False

        if coalesced:
            report = fut.result()
            return replace(report, coalesced=True)

        try:
            if dry_run:
                report = self._runner(
                    cfg,
                    dry_run=True,
                    trigger_source=trigger_source,
                    on_event=self.publish_event,
                )
            else:
                with self._write_lock, advisory_file_lock(self._lock_file_path(cfg)):
                    report = self._runner(
                        cfg,
                        dry_run=False,
                        trigger_source=trigger_source,
                        on_event=self.publish_event,
                    )
                with self._state_lock:
                    self._last_run_mono = time.monotonic()
                    self._last_run_at = report.timestamp
                    self._last_report = report
                    if trigger_source.startswith("web"):
                        self._last_manual_live_mono = time.monotonic()
                if trigger_source.startswith("web"):
                    self._wake_event.set()

            fut.set_result(report)
            return report
        except Exception as exc:
            self.publish_event("cycle_error", {"error": str(exc), "source": trigger_source})
            fut.set_exception(exc)
            raise
        finally:
            with self._state_lock:
                if self._inflight_future is fut:
                    self._inflight_future = None
                    self._inflight_dry_run = None

    def get_state_snapshot(self) -> dict[str, Any]:
        """Build Control Plane Read Model snapshot for the Web UI."""
        with self._state_lock:
            cfg = self._cfg
            inflight = self._inflight_future is not None and not self._inflight_future.done()
            inflight_dry = self._inflight_dry_run if inflight else None
            last_run_at = self._last_run_at
            next_run_at = self._next_run_at
            last_report = self._last_report.to_dict() if self._last_report else None

        providers_path = resolve_path(cfg.magpie.providers_path)
        cap_path = resolve_path(cfg.storage.capability_table_path)
        providers_etag = compute_file_etag(providers_path)
        config_etag = compute_file_etag(self._config_path)

        providers_data = load_json_if_exists(providers_path)
        group_ids = [g.id for g in cfg.groups]
        primary_gid = cfg.magpie.group_id if cfg.magpie.group_id in group_ids else group_ids[0]
        provider_models: dict[str, list[str]] = {}
        members_by_group: dict[str, list[str]] = {gid: [] for gid in group_ids}
        errors_by_group: dict[str, str | None] = {gid: None for gid in group_ids}
        providers_error: str | None = None

        if providers_data is not None:
            provider_models = extract_provider_models(providers_data)
            for gid in group_ids:
                try:
                    members_by_group[gid] = extract_group_members(providers_data, gid)
                except Exception as exc:
                    errors_by_group[gid] = str(exc)
            providers_error = errors_by_group.get(primary_gid)
        else:
            providers_error = f"providers.json not found: {providers_path}"
            for gid in group_ids:
                errors_by_group[gid] = providers_error

        cap_table = load_json_if_exists(cap_path) or {
            "schemaVersion": 1,
            "updatedAt": None,
            "leaderboard_columns": {},
            "hysteresis": {"current_head": None, "pending_head": None, "consecutive_cycles": 0},
            "hysteresis_by_group": {},
            "models": [],
        }

        manual_db_path = resolve_path(cfg.storage.manual_order_db_path)
        manual_store = ManualOrderStore(manual_db_path)
        hyst_by_group = parse_hysteresis_by_group(cap_table, group_ids)

        groups_list: list[dict[str, Any]] = []
        primary_manual = manual_store.load(primary_gid)
        for grp in cfg.groups:
            mo = primary_manual if grp.id == primary_gid else manual_store.load(grp.id)
            h = hyst_by_group[grp.id]
            gm = members_by_group[grp.id]
            groups_list.append(
                {
                    "id": grp.id,
                    "label": grp.label,
                    "enabled": grp.enabled,
                    "requiredInputModality": grp.required_input_modality,
                    "excludeInputModalities": list(grp.exclude_input_modalities),
                    "currentMembers": gm,
                    "currentHead": gm[0] if gm else None,
                    "providersError": errors_by_group[grp.id],
                    "manualOrder": {
                        "locked": mo.locked,
                        "orderedMembers": list(mo.ordered_members),
                        "updatedAt": mo.updated_at,
                    },
                    "hysteresis": {
                        "current_head": h.current_head,
                        "pending_head": h.pending_head,
                        "consecutive_cycles": h.consecutive_cycles,
                    },
                }
            )

        current_members = members_by_group[primary_gid]
        manual_scores = load_manual_scores(resolve_path(cfg.storage.manual_scores_path))
        return {
            "scheduler": {
                "intervalHours": cfg.magpie.interval_hours,
                "lastRunAt": last_run_at,
                "nextRunAt": next_run_at,
                "inFlight": inflight,
                "inFlightDryRun": inflight_dry,
                "manualCooldownRemainingSeconds": round(self._manual_cooldown_remaining(cfg), 1),
                "manualCooldownSeconds": cfg.web.manual_cooldown_seconds,
            },
            "group": {
                "id": primary_gid,
                "currentMembers": current_members,
                "currentHead": current_members[0] if current_members else None,
                "providerModels": provider_models,
                "providersEtag": providers_etag,
                "providersError": providers_error,
            },
            "groups": groups_list,
            "manualOrder": {
                "locked": primary_manual.locked,
                "orderedMembers": list(primary_manual.ordered_members),
                "updatedAt": primary_manual.updated_at,
                "dbPath": str(manual_db_path),
            },
            "capabilityTable": cap_table,
            "manualScores": manual_scores,
            "lastReport": last_report,
            "config": self._serialize_editable_config(cfg),
            "configMeta": {
                "path": str(self._config_path),
                "etag": config_etag,
            },
        }

    def _serialize_editable_config(self, cfg: AppConfig) -> dict[str, Any]:
        return {
            "magpie": {
                "base_url": cfg.magpie.base_url,
                "providers_path": cfg.magpie.providers_path,
                "group_id": cfg.magpie.group_id,
                "interval_hours": cfg.magpie.interval_hours,
            },
            "storage": {
                "capability_table_path": cfg.storage.capability_table_path,
                "backup_dir": cfg.storage.backup_dir,
                "manual_order_db_path": cfg.storage.manual_order_db_path,
                "manual_scores_path": cfg.storage.manual_scores_path,
            },
            "discovery": {
                "kilo_enabled": cfg.discovery.kilo_enabled,
                "kilo_provider_id": cfg.discovery.kilo_provider_id,
            },
            "scoring": {
                "normalization": cfg.scoring.normalization,
                "partial_source_mode": cfg.scoring.partial_source_mode,
                "require_scored": cfg.scoring.require_scored,
                "sources": {
                    "terminal_bench": {
                        "enabled": cfg.scoring.terminal_bench.enabled,
                        "weight": cfg.scoring.terminal_bench.weight,
                    },
                    "lmarena_webdev": {
                        "enabled": cfg.scoring.lmarena_webdev.enabled,
                        "weight": cfg.scoring.lmarena_webdev.weight,
                    },
                    "artificial_analysis": {
                        "enabled": cfg.scoring.artificial_analysis.enabled,
                        "weight": cfg.scoring.artificial_analysis.weight,
                        "metric": cfg.scoring.artificial_analysis.metric,
                    },
                },
            },
            "reconciliation": {
                "head_hysteresis_cycles": cfg.reconciliation.head_hysteresis_cycles,
                "sync_provider_models": cfg.reconciliation.sync_provider_models,
            },
            "probe": {
                "upstream_proxy_host": cfg.probe.upstream_proxy_host,
                "upstream_proxy_port": cfg.probe.upstream_proxy_port,
                "upstream_proxy_username": cfg.probe.upstream_proxy_username,
                "upstream_proxy_password": cfg.probe.upstream_proxy_password,
                "upstreamProxyUrl": cfg.probe.upstream_proxy_url,
            },
            "web": {
                "host": cfg.web.host,
                "port": cfg.web.port,
                "manual_cooldown_seconds": cfg.web.manual_cooldown_seconds,
            },
            "usage": {
                "enabled": cfg.usage.enabled,
                "routing_dir": cfg.usage.routing_dir,
                "pricing_path": cfg.usage.pricing_path,
                "usd_to_cny": cfg.usage.usd_to_cny,
                "include_probes": cfg.usage.include_probes,
            },
            "radar": {
                "enabled": cfg.radar.enabled,
                "state_path": cfg.radar.state_path,
                "refresh_interval_hours": cfg.radar.refresh_interval_hours,
                "free_llm_base_url": cfg.radar.free_llm_base_url,
                "awesome_readme_url": cfg.radar.awesome_readme_url,
            },
            "groups": [
                {
                    "id": g.id,
                    "label": g.label,
                    "required_input_modality": g.required_input_modality or "",
                    "exclude_input_modalities": list(g.exclude_input_modalities),
                    "enabled": g.enabled,
                }
                for g in cfg.groups
            ],
        }

    def update_config(
        self,
        patch_data: dict[str, Any],
        expected_etag: str | None,
    ) -> dict[str, Any]:
        """Validate, check If-Match ETag, atomically persist TOML, and wake scheduler."""
        with self._write_lock:
            current_etag = compute_file_etag(self._config_path)
            if expected_etag is not None and expected_etag != current_etag:
                raise ConflictError(
                    f"Config changed concurrently (expected {expected_etag}, actual {current_etag})."
                )

            with self._state_lock:
                cur = self._cfg

            if "interval_hours" in patch_data:
                next_interval_hours = patch_data["interval_hours"]
            else:
                next_interval_hours = cur.magpie.interval_hours

            merged = {
                "magpie": {
                    "base_url": cur.magpie.base_url,
                    "providers_path": cur.magpie.providers_path,
                    "group_id": cur.magpie.group_id,
                    "interval_hours": next_interval_hours,
                },
                "storage": {
                    "capability_table_path": cur.storage.capability_table_path,
                    "backup_dir": cur.storage.backup_dir,
                    "manual_order_db_path": cur.storage.manual_order_db_path,
                },
                "discovery": {
                    "openrouter_models_url": cur.discovery.openrouter_models_url,
                    "opencode_zen_models_url": cur.discovery.opencode_zen_models_url,
                    "kilo_enabled": patch_data.get("kilo_enabled", cur.discovery.kilo_enabled),
                    "kilo_models_url": cur.discovery.kilo_models_url,
                    "kilo_provider_id": cur.discovery.kilo_provider_id,
                    "request_timeout_seconds": cur.discovery.request_timeout_seconds,
                },
                "filter": {
                    "require_zero_pricing": cur.filter.require_zero_pricing,
                    "required_output_modalities": list(cur.filter.required_output_modalities),
                    "required_input_modality": cur.filter.required_input_modality,
                    "require_tools": cur.filter.require_tools,
                    "exclude_types": list(cur.filter.exclude_types),
                    "exclude_id_substrings": list(cur.filter.exclude_id_substrings),
                    "exclude_ids": list(cur.filter.exclude_ids),
                },
                "scoring": {
                    "normalization": patch_data.get("normalization", cur.scoring.normalization),
                    "partial_source_mode": patch_data.get(
                        "partial_source_mode", cur.scoring.partial_source_mode
                    ),
                    "require_scored": patch_data.get(
                        "require_scored", cur.scoring.require_scored
                    ),
                    "unscored_tiebreakers": list(cur.scoring.unscored_tiebreakers),
                    "sources": {
                        "terminal_bench": {
                            "enabled": patch_data.get(
                                "terminal_bench_enabled", cur.scoring.terminal_bench.enabled
                            ),
                            "weight": patch_data.get(
                                "terminal_bench_weight", cur.scoring.terminal_bench.weight
                            ),
                            "url": cur.scoring.terminal_bench.url,
                            "version_policy": cur.scoring.terminal_bench.version_policy,
                        },
                        "lmarena_webdev": {
                            "enabled": patch_data.get(
                                "lmarena_webdev_enabled", cur.scoring.lmarena_webdev.enabled
                            ),
                            "weight": patch_data.get(
                                "lmarena_webdev_weight", cur.scoring.lmarena_webdev.weight
                            ),
                            "primary_url": cur.scoring.lmarena_webdev.primary_url,
                            "hf_dataset": cur.scoring.lmarena_webdev.hf_dataset,
                            "hf_subset": cur.scoring.lmarena_webdev.hf_subset,
                            "hf_split": cur.scoring.lmarena_webdev.hf_split,
                            "category": cur.scoring.lmarena_webdev.category,
                        },
                        "artificial_analysis": {
                            "enabled": patch_data.get(
                                "artificial_analysis_enabled", cur.scoring.artificial_analysis.enabled
                            ),
                            "weight": patch_data.get(
                                "artificial_analysis_weight", cur.scoring.artificial_analysis.weight
                            ),
                            "url": cur.scoring.artificial_analysis.url,
                            "metric": patch_data.get(
                                "artificial_analysis_metric", cur.scoring.artificial_analysis.metric
                            ),
                        },
                    },
                },
                "probe": {
                    "max_tokens": cur.probe.max_tokens,
                    "timeout_seconds": cur.probe.timeout_seconds,
                    "concurrency": cur.probe.concurrency,
                    # 兜底直连的显式代理；网页保存其他配置时必须原样带回，否则会被默认值清空。
                    "upstream_proxy_host": patch_data.get(
                        "upstream_proxy_host", cur.probe.upstream_proxy_host
                    ),
                    "upstream_proxy_port": patch_data.get(
                        "upstream_proxy_port", cur.probe.upstream_proxy_port
                    )
                    or 0,
                    "upstream_proxy_username": patch_data.get(
                        "upstream_proxy_username", cur.probe.upstream_proxy_username
                    ),
                    "upstream_proxy_password": patch_data.get(
                        "upstream_proxy_password", cur.probe.upstream_proxy_password
                    ),
                },
                "reconciliation": {
                    "head_hysteresis_cycles": patch_data.get(
                        "head_hysteresis_cycles", cur.reconciliation.head_hysteresis_cycles
                    ),
                    "sync_provider_models": patch_data.get(
                        "sync_provider_models", cur.reconciliation.sync_provider_models
                    ),
                },
                "web": {
                    "host": cur.web.host,
                    "port": cur.web.port,
                    "manual_cooldown_seconds": patch_data.get(
                        "manual_cooldown_seconds", cur.web.manual_cooldown_seconds
                    ),
                },
                "usage": {
                    "enabled": cur.usage.enabled,
                    "routing_dir": cur.usage.routing_dir,
                    "pricing_path": cur.usage.pricing_path,
                    "usd_to_cny": patch_data.get("usd_to_cny", cur.usage.usd_to_cny),
                    "deepseek_pricing_url": cur.usage.deepseek_pricing_url,
                    "include_probes": patch_data.get("include_probes", cur.usage.include_probes),
                },
                "radar": {
                    "enabled": patch_data.get("radar_enabled", cur.radar.enabled),
                    "state_path": cur.radar.state_path,
                    "refresh_interval_hours": patch_data.get(
                        "radar_refresh_interval_hours", cur.radar.refresh_interval_hours
                    ),
                    "free_llm_base_url": cur.radar.free_llm_base_url,
                    "awesome_readme_url": cur.radar.awesome_readme_url,
                },
                "groups": self._merge_groups_patch(cur, patch_data),
            }
            new_cfg = parse_config_dict(merged)
            toml_text = render_config_toml(new_cfg)
            atomic_write_text(self._config_path, toml_text)

        with self._state_lock:
            self._cfg = new_cfg
            interval_seconds = max(1800.0, float(new_cfg.magpie.interval_hours) * 3600.0)
            if self._last_run_mono is None:
                rem = interval_seconds
            else:
                rem = max(0.0, interval_seconds - (time.monotonic() - self._last_run_mono))
            self._next_run_at = (
                datetime.fromtimestamp(time.time() + rem, tz=timezone.utc)
                .replace(microsecond=0)
                .isoformat()
                .replace("+00:00", "Z")
            )
        self._wake_event.set()
        self.publish_event(
            "config_updated",
            {"interval_hours": new_cfg.magpie.interval_hours, "etag": compute_file_etag(self._config_path)},
        )
        return self.get_state_snapshot()

    def _merge_groups_patch(self, cur: AppConfig, patch_data: dict[str, Any]) -> list[dict[str, Any]]:
        if isinstance(patch_data.get("groups"), list):
            return list(patch_data["groups"])
        group_patch = patch_data.get("group_patch")
        out = [
            {
                "id": g.id,
                "label": g.label,
                "required_input_modality": g.required_input_modality or "",
                "exclude_input_modalities": list(g.exclude_input_modalities),
                "enabled": g.enabled,
            }
            for g in cur.groups
        ]
        if isinstance(group_patch, dict) and group_patch.get("id"):
            target_id = str(group_patch["id"])
            for item in out:
                if item["id"] == target_id:
                    if "label" in group_patch:
                        item["label"] = str(group_patch["label"])
                    if "required_input_modality" in group_patch:
                        item["required_input_modality"] = str(
                            group_patch["required_input_modality"] or ""
                        )
                    if "exclude_input_modalities" in group_patch:
                        raw_ex = group_patch.get("exclude_input_modalities") or []
                        item["exclude_input_modalities"] = [
                            str(x).lower() for x in raw_ex if str(x).strip()
                        ]
                    if "enabled" in group_patch:
                        item["enabled"] = bool(group_patch["enabled"])
        return out

    def _resolve_target_group_id(self, cfg: AppConfig, group_id: str | None) -> str:
        valid_ids = [g.id for g in cfg.groups]
        if group_id is None:
            return cfg.magpie.group_id if cfg.magpie.group_id in valid_ids else valid_ids[0]
        if group_id not in valid_ids:
            raise ValueError(f"Unknown group id: {group_id}")
        return group_id

    def _update_cap_hysteresis(
        self,
        cap_table: dict[str, Any],
        gid: str,
        head_id: str,
        primary_gid: str,
    ) -> None:
        entry = {
            "current_head": head_id,
            "pending_head": None,
            "consecutive_cycles": 0,
        }
        h_map = dict(cap_table.get("hysteresis_by_group") or {})
        h_map[gid] = entry
        cap_table["hysteresis_by_group"] = h_map
        if gid == primary_gid:
            cap_table["hysteresis"] = entry

    def list_backups(self) -> dict[str, Any]:
        with self._state_lock:
            cfg = self._cfg
        providers_path = resolve_path(cfg.magpie.providers_path)
        backup_dir = resolve_path(cfg.storage.backup_dir)
        providers_data = load_json_if_exists(providers_path)
        group_ids = [g.id for g in cfg.groups]
        primary_gid = cfg.magpie.group_id if cfg.magpie.group_id in group_ids else group_ids[0]
        current_members_by_group: dict[str, list[str]] = {}
        if providers_data is not None:
            for gid in group_ids:
                try:
                    current_members_by_group[gid] = extract_group_members(providers_data, gid)
                except ValueError:
                    current_members_by_group[gid] = []
        current_members = current_members_by_group.get(primary_gid, [])
        return {
            "providersEtag": compute_file_etag(providers_path),
            "currentMembers": current_members,
            "currentMembersByGroup": current_members_by_group,
            "backups": list_provider_backups(
                backup_dir,
                primary_gid,
                current_members,
                group_ids=group_ids,
                current_members_by_group=current_members_by_group,
            ),
        }

    def rollback_backup(
        self,
        backup_name: str,
        expected_etag: str | None,
    ) -> dict[str, Any]:
        """Atomically restore providers.json from backup with ETag check & /v1/models verification."""
        with self._state_lock:
            cfg = self._cfg
        providers_path = resolve_path(cfg.magpie.providers_path)
        backup_dir = resolve_path(cfg.storage.backup_dir)

        group_ids = [g.id for g in cfg.groups]
        primary_gid = cfg.magpie.group_id if cfg.magpie.group_id in group_ids else group_ids[0]

        with self._write_lock, advisory_file_lock(self._lock_file_path(cfg)):
            current_etag = compute_file_etag(providers_path)
            if expected_etag is not None and expected_etag != current_etag:
                raise ConflictError(
                    f"providers.json changed concurrently (expected {expected_etag}, actual {current_etag})."
                )
            pre_backup, restored_members = atomic_restore_providers_backup(
                providers_path=providers_path,
                backup_dir=backup_dir,
                backup_name=backup_name,
                group_id=primary_gid,
            )
            now_iso = (
                datetime.now(timezone.utc)
                .replace(microsecond=0)
                .isoformat()
                .replace("+00:00", "Z")
            )
            store = ManualOrderStore(resolve_path(cfg.storage.manual_order_db_path))
            for gid in group_ids:
                store.unlock(gid, updated_at=now_iso)
            online, verify_msg = self._verify_fn(
                cfg.magpie.base_url, [g.id for g in cfg.groups if g.enabled]
            )

        result = {
            "restoredFrom": backup_name,
            "preRollbackBackup": str(pre_backup),
            "restoredMembers": restored_members,
            "postVerifyOnline": online,
            "verifyMessage": verify_msg,
            "providersEtag": compute_file_etag(providers_path),
        }
        self.publish_event("rollback_completed", result)
        return result

    def set_manual_order(
        self,
        desired_members: list[str],
        expected_etag: str | None,
        group_id: str | None = None,
    ) -> dict[str, Any]:
        """Persist manual drag order in SQLite and atomically update providers.json."""
        if not isinstance(desired_members, list) or not desired_members:
            raise ValueError("members must be a non-empty list")
        cleaned = [str(m).strip() for m in desired_members]
        if any(not m for m in cleaned) or len(set(cleaned)) != len(cleaned):
            raise ValueError("members must contain unique non-empty model IDs")

        with self._state_lock:
            cfg = self._cfg
        gid = self._resolve_target_group_id(cfg, group_id)
        primary_gid = self._resolve_target_group_id(cfg, None)
        providers_path = resolve_path(cfg.magpie.providers_path)
        backup_dir = resolve_path(cfg.storage.backup_dir)
        cap_path = resolve_path(cfg.storage.capability_table_path)
        manual_db_path = resolve_path(cfg.storage.manual_order_db_path)

        now_iso = (
            datetime.now(timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )

        with self._write_lock, advisory_file_lock(self._lock_file_path(cfg)):
            current_etag = compute_file_etag(providers_path)
            if expected_etag is not None and expected_etag != current_etag:
                raise ConflictError(
                    f"providers.json changed concurrently (expected {expected_etag}, actual {current_etag})."
                )
            providers_data = load_json_if_exists(providers_path)
            if providers_data is None:
                raise FileNotFoundError(f"providers.json not found: {providers_path}")
            current_members = extract_group_members(providers_data, gid)

            if set(cleaned) != set(current_members) or len(cleaned) != len(current_members):
                raise ValueError(
                    f"Manual drag only supports reordering existing {gid} members"
                )

            written = False
            backup_path_str: str | None = None
            post_verify_online: bool | None = None
            verify_msg = "unchanged"

            if cleaned != current_members:
                backup_path = atomic_update_providers_groups(
                    providers_path=providers_path,
                    backup_dir=backup_dir,
                    group_members_by_id={gid: tuple(cleaned)},
                    provider_ticks_to_add=None,
                )
                written = True
                backup_path_str = str(backup_path)
                post_verify_online, verify_msg = self._verify_fn(
                    cfg.magpie.base_url, [gid]
                )

            ManualOrderStore(manual_db_path).save(
                gid,
                ManualOrderState(
                    locked=True,
                    ordered_members=tuple(cleaned),
                    updated_at=now_iso,
                ),
                updated_at=now_iso,
            )

            cap_table = load_json_if_exists(cap_path)
            if cap_table is not None:
                self._update_cap_hysteresis(cap_table, gid, cleaned[0], primary_gid)
                atomic_write_json(cap_path, cap_table)

        result = {
            "groupId": gid,
            "written": written,
            "members": cleaned,
            "backupPath": backup_path_str,
            "postVerifyOnline": post_verify_online,
            "verifyMessage": verify_msg,
            "providersEtag": compute_file_etag(providers_path),
            "locked": True,
        }
        self.publish_event("manual_order_updated", result)
        return result

    def unlock_manual_order(self, group_id: str | None = None) -> dict[str, Any]:
        """Clear manual order lock and immediately re-sort target group by capability-table ranks."""
        with self._state_lock:
            cfg = self._cfg
        gid = self._resolve_target_group_id(cfg, group_id)
        primary_gid = self._resolve_target_group_id(cfg, None)
        now_iso = (
            datetime.now(timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
        providers_path = resolve_path(cfg.magpie.providers_path)
        backup_dir = resolve_path(cfg.storage.backup_dir)
        cap_path = resolve_path(cfg.storage.capability_table_path)

        resorted = False
        with self._write_lock, advisory_file_lock(self._lock_file_path(cfg)):
            ManualOrderStore(resolve_path(cfg.storage.manual_order_db_path)).unlock(
                gid, updated_at=now_iso
            )
            cap_table = load_json_if_exists(cap_path)
            providers_data = load_json_if_exists(providers_path)
            if cap_table is not None and providers_data is not None:
                rank_by_id: dict[str, int] = {}
                for item in (cap_table.get("models") or ()):
                    if not isinstance(item, dict) or not item.get("id"):
                        continue
                    ranks_map = item.get("ranksByGroup")
                    if isinstance(ranks_map, dict) and gid in ranks_map:
                        r_val = ranks_map[gid]
                    else:
                        r_val = item.get("rank") if gid == primary_gid else None
                    if r_val is not None:
                        rank_by_id[str(item["id"])] = int(r_val)
                if rank_by_id:
                    current_members = extract_group_members(providers_data, gid)
                    sorted_members = [
                        mid
                        for _, mid in sorted(
                            enumerate(current_members),
                            key=lambda pair: (rank_by_id.get(pair[1], 999999), pair[0]),
                        )
                    ]
                    if sorted_members and sorted_members != current_members:
                        atomic_update_providers_groups(
                            providers_path=providers_path,
                            backup_dir=backup_dir,
                            group_members_by_id={gid: tuple(sorted_members)},
                            provider_ticks_to_add=None,
                        )
                        self._update_cap_hysteresis(
                            cap_table, gid, sorted_members[0], primary_gid
                        )
                        atomic_write_json(cap_path, cap_table)
                        self._verify_fn(cfg.magpie.base_url, [gid])
                        resorted = True

        self.publish_event(
            "manual_order_unlocked",
            {"groupId": gid, "at": now_iso, "resortedFromCapabilityTable": resorted},
        )
        return self.get_state_snapshot()

    def start_scheduler(self, run_immediately: bool = True) -> None:
        if self._scheduler_thread is not None and self._scheduler_thread.is_alive():
            return
        self._stop_event.clear()
        self._scheduler_thread = threading.Thread(
            target=self._scheduler_loop,
            args=(run_immediately,),
            name="model-pick-scheduler",
            daemon=True,
        )
        self._scheduler_thread.start()

    def stop_scheduler(self) -> None:
        self._stop_event.set()
        self._wake_event.set()
        if self._scheduler_thread is not None:
            self._scheduler_thread.join(timeout=5)

    def _scheduler_loop(self, run_immediately: bool) -> None:
        if run_immediately:
            try:
                self.trigger_cycle(dry_run=False, trigger_source="scheduler")
            except Exception as exc:
                self.publish_event("cycle_error", {"error": str(exc), "source": "scheduler"})
                with self._state_lock:
                    if self._last_run_mono is None:
                        self._last_run_mono = time.monotonic()

        while not self._stop_event.is_set():
            with self._state_lock:
                interval_seconds = max(1800.0, float(self._cfg.magpie.interval_hours) * 3600.0)
                last_mono = self._last_run_mono

            if last_mono is None:
                remaining = interval_seconds
            else:
                elapsed = time.monotonic() - last_mono
                remaining = max(0.0, interval_seconds - elapsed)

            if remaining <= 0.0:
                try:
                    self.trigger_cycle(dry_run=False, trigger_source="scheduler")
                except Exception as exc:
                    self.publish_event("cycle_error", {"error": str(exc), "source": "scheduler"})
                    with self._state_lock:
                        self._last_run_mono = time.monotonic()
                with self._state_lock:
                    radar_enabled = self._cfg.radar.enabled
                if radar_enabled:
                    try:
                        self.get_radar_snapshot(refresh=False)
                    except Exception:
                        pass
                continue

            self._update_next_run_timestamp(remaining)
            self._wake_event.wait(timeout=remaining)
            self._wake_event.clear()

    def get_daily_usage(
        self,
        date_str: str | None = None,
        refresh_official: bool = False,
        deepseek_fetcher: Callable[[str, int], list[OfficialPriceRule]] | None = None,
    ) -> dict[str, Any]:
        """Compute daily token usage & official CNY cost for free groups + probes."""
        with self._state_lock:
            cfg = self._cfg

        routing_dir = resolve_path(cfg.usage.routing_dir)
        pricing_path = resolve_path(cfg.usage.pricing_path)
        available_dates = list_available_usage_dates(routing_dir)
        bj_today = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m-%d")
        if date_str:
            target_date = date_str
        elif bj_today in available_dates or not available_dates:
            target_date = bj_today
        else:
            target_date = available_dates[0]

        rules, updated_at, stored_fx = load_pricing_store(pricing_path)
        fx = float(stored_fx) if stored_fx is not None else float(cfg.usage.usd_to_cny)
        has_deepseek = any(r.source == "deepseek_official" for r in rules.values())
        fetch_error: str | None = None

        if refresh_official or not has_deepseek:
            fetcher = deepseek_fetcher or fetch_deepseek_official_pricing
            try:
                fetched_rules = fetcher(
                    cfg.usage.deepseek_pricing_url, cfg.discovery.request_timeout_seconds
                )
                now_iso = (
                    datetime.now(timezone.utc)
                    .replace(microsecond=0)
                    .isoformat()
                    .replace("+00:00", "Z")
                )
                with self._write_lock:
                    cur_rules, _, cur_fx = load_pricing_store(pricing_path)
                    fx = float(cur_fx) if cur_fx is not None else fx
                    for r in fetched_rules:
                        # Respect user's manual override if explicitly edited, unless refresh forced
                        existing = cur_rules.get(r.canonical_key)
                        if refresh_official or existing is None or existing.source == "deepseek_official":
                            cur_rules[r.canonical_key] = r
                    save_pricing_store(pricing_path, cur_rules, updated_at=now_iso, usd_to_cny=fx)
                    rules = cur_rules
                    updated_at = now_iso
            except Exception as exc:
                fetch_error = str(exc)

        records = load_routing_usage_records(routing_dir, target_date)
        group_models = tuple(f"group/{g.id}" for g in cfg.groups)
        agg = aggregate_daily_usage(
            records=records,
            target_date=target_date,
            price_rules=rules,
            usd_to_cny=fx,
            group_models=group_models,
            include_probes=cfg.usage.include_probes,
        )
        agg["availableDates"] = available_dates
        agg["officialPricingUpdatedAt"] = updated_at
        agg["pricingFetchError"] = fetch_error
        return agg

    def upsert_usage_pricing(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Persist manual official price rule or USD->CNY rate, then return updated daily usage."""
        with self._state_lock:
            cfg = self._cfg
        pricing_path = resolve_path(cfg.usage.pricing_path)
        now_iso = (
            datetime.now(timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
        with self._write_lock:
            rules, _, stored_fx = load_pricing_store(pricing_path)
            fx = float(stored_fx) if stored_fx is not None else float(cfg.usage.usd_to_cny)
            if "usdToCny" in payload and payload["usdToCny"] is not None:
                new_fx = float(payload["usdToCny"])
                if new_fx <= 0:
                    raise ValueError("usdToCny must be > 0")
                fx = new_fx
            if payload.get("canonicalKey"):
                rule_data = dict(payload)
                rule_data["source"] = "manual"
                rule = OfficialPriceRule.from_dict(rule_data)
                rules[rule.canonical_key] = rule
            save_pricing_store(pricing_path, rules, updated_at=now_iso, usd_to_cny=fx)

        date_str = str(payload["date"]) if payload.get("date") else None
        return self.get_daily_usage(date_str=date_str, refresh_official=False)

    def update_manual_scores(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Save manual leaderboard score overrides, recompute ranks, and re-sort unlocked groups."""
        model_id = str(payload.get("modelId") or "").strip()
        if not model_id:
            raise ValueError("modelId must be non-empty")
        raw_scores = payload.get("scores")
        if not isinstance(raw_scores, dict):
            raise ValueError("scores must be an object")

        valid_sources = {"artificial_analysis", "terminal_bench", "lmarena_webdev"}
        cleaned_patch: dict[str, float | None] = {}
        for src, val in raw_scores.items():
            if src not in valid_sources:
                raise ValueError(f"Unsupported leaderboard source: {src}")
            if val is None or val == "":
                cleaned_patch[src] = None
            else:
                num = float(val)
                if num < 0:
                    raise ValueError(f"Score for {src} must be >= 0")
                cleaned_patch[src] = num

        with self._state_lock:
            cfg = self._cfg

        now_iso = (
            datetime.now(timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
        scores_path = resolve_path(cfg.storage.manual_scores_path)
        cap_path = resolve_path(cfg.storage.capability_table_path)
        providers_path = resolve_path(cfg.magpie.providers_path)
        backup_dir = resolve_path(cfg.storage.backup_dir)
        manual_store = ManualOrderStore(resolve_path(cfg.storage.manual_order_db_path))
        primary_gid = self._resolve_target_group_id(cfg, None)

        updated_groups: list[str] = []
        skipped_locked_groups: list[str] = []

        with self._write_lock, advisory_file_lock(self._lock_file_path(cfg)):
            overrides = load_manual_scores(scores_path)
            entry = dict(overrides.get(model_id) or {})
            for src, val in cleaned_patch.items():
                if val is None:
                    entry.pop(src, None)
                else:
                    entry[src] = val
            if entry:
                overrides[model_id] = entry
            else:
                overrides.pop(model_id, None)
            save_manual_scores(scores_path, overrides, updated_at=now_iso)

            cap_table = load_json_if_exists(cap_path)
            if cap_table is not None:
                cap_table = apply_manual_scores_to_capability_table(
                    cap_table=cap_table,
                    manual_scores=overrides,
                    scoring_cfg=cfg.scoring,
                    updated_at=now_iso,
                    primary_group_id=primary_gid,
                )
                atomic_write_json(cap_path, cap_table)

                providers_data = load_json_if_exists(providers_path)
                if providers_data is not None:
                    group_updates: dict[str, tuple[str, ...]] = {}
                    for grp in cfg.groups:
                        if not grp.enabled:
                            continue
                        gid = grp.id
                        if manual_store.load(gid).locked:
                            skipped_locked_groups.append(gid)
                            continue
                        rank_by_id: dict[str, int] = {}
                        for item in cap_table.get("models") or ():
                            if not isinstance(item, dict) or not item.get("id"):
                                continue
                            ranks_map = item.get("ranksByGroup") or {}
                            r_val = ranks_map.get(gid) if gid in ranks_map else (item.get("rank") if gid == primary_gid else None)
                            if r_val is not None:
                                rank_by_id[str(item["id"])] = int(r_val)
                        if not rank_by_id:
                            continue
                        current_members = extract_group_members(providers_data, gid)
                        sorted_members = [
                            mid
                            for _, mid in sorted(
                                enumerate(current_members),
                                key=lambda pair: (rank_by_id.get(pair[1], 999999), pair[0]),
                            )
                        ]
                        if sorted_members and sorted_members != current_members:
                            group_updates[gid] = tuple(sorted_members)
                            self._update_cap_hysteresis(
                                cap_table, gid, sorted_members[0], primary_gid
                            )
                    if group_updates:
                        atomic_update_providers_groups(
                            providers_path=providers_path,
                            backup_dir=backup_dir,
                            group_members_by_id=group_updates,
                            provider_ticks_to_add=None,
                        )
                        atomic_write_json(cap_path, cap_table)
                        self._verify_fn(cfg.magpie.base_url, list(group_updates.keys()))
                        updated_groups = list(group_updates.keys())

        self.publish_event(
            "manual_scores_updated",
            {
                "modelId": model_id,
                "updatedGroups": updated_groups,
                "skippedLockedGroups": skipped_locked_groups,
                "at": now_iso,
            },
        )
        state = self.get_state_snapshot()
        state["scoreUpdateResult"] = {
            "modelId": model_id,
            "updatedGroups": updated_groups,
            "skippedLockedGroups": skipped_locked_groups,
        }
        return state

    def _is_radar_cache_stale(self, fetched_at: str | None, interval_hours: float) -> bool:
        if not fetched_at:
            return True
        try:
            ts = str(fetched_at).replace("Z", "+00:00")
            dt = datetime.fromisoformat(ts)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            age_seconds = (datetime.now(timezone.utc) - dt).total_seconds()
            return age_seconds >= max(0.5, float(interval_hours)) * 3600.0
        except ValueError:
            return True

    def get_radar_snapshot(
        self,
        refresh: bool = False,
        catalog_fetcher: Callable[..., tuple[list[dict[str, Any]], list[str]]] | None = None,
    ) -> dict[str, Any]:
        """Return merged dual-source free-channel radar annotated with local magpie state."""
        with self._state_lock:
            cfg = self._cfg
        radar_path = resolve_path(cfg.radar.state_path)
        providers_path = resolve_path(cfg.magpie.providers_path)

        state = load_radar_state(radar_path)
        stale = (not state["providers"]) or self._is_radar_cache_stale(
            state.get("fetchedAt"), cfg.radar.refresh_interval_hours
        )
        if refresh or stale:
            fetcher = catalog_fetcher or fetch_radar_catalog
            now_iso = (
                datetime.now(timezone.utc)
                .replace(microsecond=0)
                .isoformat()
                .replace("+00:00", "Z")
            )
            fetched_providers, fetch_errors = fetcher(
                cfg.radar, cfg.discovery.request_timeout_seconds
            )
            with self._write_lock:
                cur_state = load_radar_state(radar_path)
                cur_state["fetchErrors"] = fetch_errors
                if fetched_providers:
                    cur_state["providers"] = fetched_providers
                    cur_state["fetchedAt"] = now_iso
                save_radar_state(radar_path, cur_state)
                state = cur_state

        providers_data = load_json_if_exists(providers_path)
        providers_etag = compute_file_etag(providers_path)
        cap_table = load_json_if_exists(resolve_path(cfg.storage.capability_table_path))
        annotated = annotate_radar_with_local_state(
            providers=state["providers"],
            providers_data=providers_data,
            user_overrides=state["userOverrides"],
            probe_results=state["probeResults"],
            capability_table=cap_table,
        )

        summary = {
            "total": len(annotated),
            "connected": sum(1 for p in annotated if p["connected"]),
            "noCard": sum(1 for p in annotated if p["effectiveCardStatus"] == "no_card"),
            "cardRequired": sum(1 for p in annotated if p["effectiveCardStatus"] == "card_required"),
            "unknown": sum(1 for p in annotated if p["effectiveCardStatus"] == "unknown"),
        }
        return {
            "fetchedAt": state.get("fetchedAt"),
            "refreshIntervalHours": cfg.radar.refresh_interval_hours,
            "fetchErrors": list(state.get("fetchErrors") or ()),
            "providersEtag": providers_etag,
            "providers": annotated,
            "summary": summary,
        }

    def update_radar_card_status(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Persist or clear user-verified card-requirement status for a radar provider."""
        raw_pid = str(payload.get("providerId") or "").strip()
        if not raw_pid:
            raise ValueError("providerId must be non-empty")
        cid = canonical_provider_id(raw_pid)
        raw_status = str(payload.get("cardStatus") or "").strip().lower()
        note = str(payload.get("note") or "").strip()[:200]

        if raw_status not in ("", "follow_upstream", "no_card", "card_required"):
            raise ValueError("cardStatus must be 'no_card', 'card_required', or 'follow_upstream'")

        with self._state_lock:
            cfg = self._cfg
        radar_path = resolve_path(cfg.radar.state_path)
        now_iso = (
            datetime.now(timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
        with self._write_lock:
            state = load_radar_state(radar_path)
            overrides = dict(state.get("userOverrides") or {})
            if raw_status in ("", "follow_upstream"):
                overrides.pop(cid, None)
                effective = "follow_upstream"
            else:
                overrides[cid] = {
                    "cardStatus": raw_status,
                    "note": note,
                    "updatedAt": now_iso,
                }
                effective = raw_status
            state["userOverrides"] = overrides
            save_radar_state(radar_path, state)

        self.publish_event(
            "radar_updated",
            {"providerId": cid, "cardStatus": effective, "at": now_iso},
        )
        return self.get_radar_snapshot(refresh=False)

    def connect_radar_provider(
        self,
        payload: dict[str, Any],
        expected_etag: str | None,
    ) -> dict[str, Any]:
        """Atomically add or merge a single radar provider into providers.json.

        Plaintext ``apiKey`` is never echoed in responses, SSE events, or errors.
        """
        with self._state_lock:
            cfg = self._cfg
        providers_path = resolve_path(cfg.magpie.providers_path)
        backup_dir = resolve_path(cfg.storage.backup_dir)

        provider_id = str(payload.get("providerId") or "").strip()
        name = str(payload.get("name") or provider_id).strip()
        chat_url = str(payload.get("chatUrl") or payload.get("baseUrl") or "").strip()
        api_key = str(payload.get("apiKey") or "").strip() or None
        raw_models = payload.get("models") or ()
        if isinstance(raw_models, str):
            models_tuple = tuple(m.strip() for m in raw_models.split(",") if m.strip())
        elif isinstance(raw_models, (list, tuple)):
            models_tuple = tuple(str(m).strip() for m in raw_models if str(m).strip())
        else:
            models_tuple = ()
        website = str(payload.get("website") or "").strip() or None
        keys_url = str(payload.get("keysUrl") or "").strip() or None

        now_iso = (
            datetime.now(timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
        with self._write_lock, advisory_file_lock(self._lock_file_path(cfg)):
            current_etag = compute_file_etag(providers_path)
            if not expected_etag or expected_etag != current_etag:
                raise ConflictError(
                    f"providers.json ETag conflict: expected {expected_etag}, current {current_etag}"
                )
            backup_path, created = atomic_upsert_provider(
                providers_path=providers_path,
                backup_dir=backup_dir,
                provider_id=provider_id,
                name=name,
                chat_url=chat_url,
                api_key=api_key,
                models_to_add=models_tuple,
                website=website,
                keys_url=keys_url,
            )
            enabled_group_ids = [g.id for g in cfg.groups if g.enabled]
            online, _ = self._verify_fn(cfg.magpie.base_url, enabled_group_ids)

        self.publish_event(
            "radar_provider_connected",
            {
                "providerId": provider_id,
                "created": created,
                "backupPath": backup_path.name,
                "postVerifyOnline": online,
                "at": now_iso,
            },
        )
        snapshot = self.get_radar_snapshot(refresh=False)
        snapshot["connectResult"] = {
            "providerId": provider_id,
            "created": created,
            "backupPath": str(backup_path),
            "postVerifyOnline": online,
        }
        return snapshot

    def remove_radar_provider(
        self,
        provider_id: str,
        expected_etag: str | None,
    ) -> dict[str, Any]:
        """Atomically remove a provider and its managed-group members from providers.json."""
        pid = str(provider_id or "").strip()
        if not pid:
            raise ValueError("providerId must be non-empty")

        with self._state_lock:
            cfg = self._cfg
        providers_path = resolve_path(cfg.magpie.providers_path)
        backup_dir = resolve_path(cfg.storage.backup_dir)
        radar_path = resolve_path(cfg.radar.state_path)
        manual_store = ManualOrderStore(resolve_path(cfg.storage.manual_order_db_path))
        managed_group_ids = tuple(g.id for g in cfg.groups)
        enabled_group_ids = [g.id for g in cfg.groups if g.enabled]
        now_iso = (
            datetime.now(timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
        prefix = f"{pid}/"

        with self._write_lock, advisory_file_lock(self._lock_file_path(cfg)):
            current_etag = compute_file_etag(providers_path)
            if not expected_etag or expected_etag != current_etag:
                raise ConflictError(
                    f"providers.json ETag conflict: expected {expected_etag}, current {current_etag}"
                )
            backup_path, removed_count = atomic_remove_provider(
                providers_path=providers_path,
                backup_dir=backup_dir,
                provider_id=pid,
                group_ids=managed_group_ids,
            )
            for gid in managed_group_ids:
                mo = manual_store.load(gid)
                if mo.locked:
                    kept = tuple(m for m in mo.ordered_members if not m.startswith(prefix))
                    if kept != mo.ordered_members:
                        manual_store.save(
                            gid,
                            ManualOrderState(
                                locked=bool(kept),
                                ordered_members=kept,
                                updated_at=now_iso,
                            ),
                            updated_at=now_iso,
                        )
            r_state = load_radar_state(radar_path)
            cur_probes = dict(r_state.get("probeResults") or {})
            cleaned_probes = {
                k: v for k, v in cur_probes.items() if not str(k).startswith(prefix)
            }
            if len(cleaned_probes) != len(cur_probes):
                r_state["probeResults"] = cleaned_probes
                save_radar_state(radar_path, r_state)

            online, _ = self._verify_fn(cfg.magpie.base_url, enabled_group_ids)

        self.publish_event(
            "radar_provider_removed",
            {
                "providerId": pid,
                "removedGroupMembers": removed_count,
                "backupPath": backup_path.name,
                "postVerifyOnline": online,
                "at": now_iso,
            },
        )
        snapshot = self.get_radar_snapshot(refresh=False)
        snapshot["removeResult"] = {
            "providerId": pid,
            "removedGroupMembers": removed_count,
            "backupPath": str(backup_path),
            "postVerifyOnline": online,
        }
        return snapshot

    def _get_cached_leaderboards(
        self,
        cfg: AppConfig,
        now_iso: str,
        lb_fetcher: Callable[[AppConfig, str], list[LeaderboardSnapshot]] | None = None,
    ) -> tuple[list[LeaderboardSnapshot], list[str]]:
        if lb_fetcher is not None:
            return lb_fetcher(cfg, now_iso), []
        with self._state_lock:
            cached = self._lb_cache
        if cached is not None and (time.monotonic() - cached[0]) < 1800.0:
            return cached[1], []

        snapshots: list[LeaderboardSnapshot] = []
        errors: list[str] = []
        tasks: list[tuple[str, Callable[[], LeaderboardSnapshot]]] = []
        if cfg.scoring.terminal_bench.enabled:
            tasks.append(
                (
                    "terminal_bench",
                    lambda: fetch_terminal_bench(
                        cfg.scoring.terminal_bench,
                        fetched_at=now_iso,
                        timeout=cfg.discovery.request_timeout_seconds,
                    ),
                )
            )
        if cfg.scoring.lmarena_webdev.enabled:
            tasks.append(
                (
                    "lmarena_webdev",
                    lambda: fetch_lmarena_webdev(
                        cfg.scoring.lmarena_webdev,
                        fetched_at=now_iso,
                        timeout=cfg.discovery.request_timeout_seconds,
                    ),
                )
            )
        if cfg.scoring.artificial_analysis.enabled:
            tasks.append(
                (
                    "artificial_analysis",
                    lambda: fetch_artificial_analysis(
                        cfg.scoring.artificial_analysis,
                        fetched_at=now_iso,
                        timeout=cfg.discovery.request_timeout_seconds,
                    ),
                )
            )

        if tasks:
            with ThreadPoolExecutor(max_workers=len(tasks)) as pool:
                fut_map = {pool.submit(fn): name for name, fn in tasks}
                for fut in as_completed(fut_map):
                    name = fut_map[fut]
                    try:
                        snapshots.append(fut.result())
                    except Exception as exc:
                        errors.append(f"leaderboard:{name}:{exc}")
        if snapshots:
            with self._state_lock:
                self._lb_cache = (time.monotonic(), snapshots)
        return snapshots, errors

    def probe_radar_target(
        self,
        payload: dict[str, Any],
        probe_fn: Callable[..., dict[str, Any]] | None = None,
        lb_fetcher: Callable[[AppConfig, str], list[LeaderboardSnapshot]] | None = None,
    ) -> dict[str, Any]:
        """Probe & strictly score a single radar model or all models of a provider.

        When the provider is not yet connected (or a transient ``apiKey`` is provided),
        probes directly against the OpenAI-compatible upstream without writing ``providers.json``
        or persisting/echoing the transient key.
        """
        raw_pid = str(payload.get("providerId") or "").strip()
        target_model_id = str(payload.get("modelId") or "").strip() or None
        transient_key = str(payload.get("apiKey") or "").strip() or None
        override_chat = str(payload.get("chatUrl") or "").strip() or None
        if not raw_pid:
            raise ValueError("providerId must be non-empty")

        with self._state_lock:
            cfg = self._cfg
        providers_path = resolve_path(cfg.magpie.providers_path)
        radar_path = resolve_path(cfg.radar.state_path)
        providers_data = load_json_if_exists(providers_path)
        radar_snapshot = self.get_radar_snapshot(refresh=False)

        cid = canonical_provider_id(raw_pid)
        target_prov = next(
            (
                p
                for p in radar_snapshot["providers"]
                if p["id"] == cid or p.get("magpieProviderId") == raw_pid
            ),
            None,
        )
        if target_prov is None:
            raise ValueError(f"Radar provider not found: {raw_pid}")

        is_connected = bool(target_prov.get("connected") and target_prov.get("magpieProviderId"))
        magpie_pid = (
            str(target_prov["magpieProviderId"])
            if is_connected
            else str(target_prov.get("suggestedMagpieId") or target_prov["id"])
        )
        if target_model_id:
            model_entry = next(
                (m for m in target_prov["models"] if m["id"] == target_model_id),
                {"id": target_model_id, "name": target_model_id, "contextWindow": "", "modalities": []},
            )
            target_models = [radar_model_to_catalog_model(magpie_pid, model_entry)]
        else:
            listed = target_prov["models"][:25]
            if not listed:
                raise ValueError("该供应商在雷达清单中暂无模型条目，请指定 modelId 探活")
            target_models = [radar_model_to_catalog_model(magpie_pid, m) for m in listed]

        now_iso = (
            datetime.now(timezone.utc)
            .replace(microsecond=0)
            .isoformat()
            .replace("+00:00", "Z")
        )
        if probe_fn is not None:
            probes = probe_fn(
                target_models,
                magpie_base_url=cfg.magpie.base_url,
                providers_data=providers_data,
                probe_cfg=cfg.probe,
                sync_provider_models=True,
                probed_at=now_iso,
                upstream_proxy=cfg.probe.upstream_proxy_url,
            )
        elif is_connected and not transient_key:
            probes = probe_candidates(
                target_models,
                magpie_base_url=cfg.magpie.base_url,
                providers_data=providers_data,
                probe_cfg=cfg.probe,
                sync_provider_models=True,
                probed_at=now_iso,
                upstream_proxy=cfg.probe.upstream_proxy_url,
            )
        else:
            if not transient_key:
                raise ValueError("请先在当前卡片填入 API Key 后再探活")
            chat_url = (
                override_chat
                or str(target_prov.get("magpieChatUrl") or "")
                or str(target_prov.get("baseUrl") or "")
            ).strip()
            if not (chat_url.startswith("http://") or chat_url.startswith("https://")):
                raise ValueError("缺少有效的 OpenAI 兼容 Base URL")
            probes = probe_upstream_direct(
                target_models,
                chat_base_url=chat_url,
                api_key=transient_key,
                probe_cfg=cfg.probe,
                probed_at=now_iso,
                upstream_proxy=cfg.probe.upstream_proxy_url,
            )
        snapshots, lb_errors = self._get_cached_leaderboards(cfg, now_iso, lb_fetcher=lb_fetcher)
        manual_scores = load_manual_scores(resolve_path(cfg.storage.manual_scores_path))
        scored_list = score_and_rank(
            target_models, snapshots, cfg.scoring, manual_scores=manual_scores
        )
        scored_by_id = {sc.model.full_id: sc for sc in scored_list}

        results_out: list[dict[str, Any]] = []
        with self._write_lock:
            state = load_radar_state(radar_path)
            saved_probes = dict(state.get("probeResults") or {})
            for m in target_models:
                pr = probes.get(m.full_id)
                sc = scored_by_id.get(m.full_id)
                entry = {
                    "fullId": m.full_id,
                    "providerId": magpie_pid,
                    "modelId": m.upstream_id,
                    "alive": bool(pr and pr.alive),
                    "statusCode": pr.status_code if pr else None,
                    "reason": pr.reason if pr else "not_probed",
                    "via": pr.via if pr else None,
                    "probedAt": now_iso,
                    "scored": bool(sc and sc.scored),
                    "score": sc.composite_score if sc else None,
                    "matchedScores": [
                        {
                            "source": ms.source_id,
                            "version": ms.version,
                            "rawScore": ms.raw_score,
                            "normalizedScore": ms.normalized_score,
                            "matchedName": ms.matched_name,
                        }
                        for ms in (sc.matched_scores if sc else ())
                    ],
                }
                saved_probes[m.full_id] = entry
                results_out.append(entry)
            state["probeResults"] = saved_probes
            save_radar_state(radar_path, state)

        self.publish_event(
            "radar_probe_done",
            {
                "providerId": magpie_pid,
                "modelId": target_model_id,
                "count": len(results_out),
                "aliveCount": sum(1 for r in results_out if r["alive"]),
                "at": now_iso,
            },
        )
        return {
            "probeResults": results_out,
            "leaderboardErrors": lb_errors,
            "radar": self.get_radar_snapshot(refresh=False),
        }
