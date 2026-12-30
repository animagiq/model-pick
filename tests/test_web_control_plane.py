"""Unit and HTTP integration tests for Option A Control Plane & dynamic scheduling."""

from __future__ import annotations

import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from model_pick.adapters.manual_order import ManualOrderStore
from model_pick.adapters.storage import compute_file_etag
from model_pick.config import (
    AppConfig,
    MagpieConfig,
    ProbeConfig,
    ReconcileConfig,
    StorageConfig,
    WebConfig,
    load_config,
)
from model_pick.pipeline import CycleReport
from model_pick.runtime import ConflictError, ControlPlaneCoordinator, DebounceError
from model_pick.web.security import validate_csrf_headers
from model_pick.web.server import create_web_server


def _write_temp_providers(path: Path, members: list[str], text_members: list[str] | None = None) -> None:
    payload = {
        "providers": [
            {"id": "openrouter", "models": ["meta/muse-ember-1.1:free"]},
            {"id": "opencode-zen", "models": ["deepseek-v4.1-flash-free"]},
        ],
        "groups": [
            {
                "id": "free-loop",
                "name": "免费切换",
                "routing": "drain",
                "context": 512000,
                "members": members,
            },
            {
                "id": "free-text-loop",
                "name": "free-text-loop",
                "members": text_members if text_members is not None else list(members),
            },
        ],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


class SecurityAndConfigTests(unittest.TestCase):
    def test_csrf_validation_blocks_missing_or_cross_site_origins(self) -> None:
        ok, _ = validate_csrf_headers(
            {"Host": "127.0.0.1:8425", "Origin": "http://127.0.0.1:8425"}, 8425
        )
        self.assertTrue(ok)

        bad_missing, reason1 = validate_csrf_headers({"Host": "127.0.0.1:8425"}, 8425)
        self.assertFalse(bad_missing)
        self.assertEqual(reason1, "missing_origin_or_referer")

        bad_origin, reason2 = validate_csrf_headers(
            {"Host": "127.0.0.1:8425", "Origin": "https://evil.example"}, 8425
        )
        self.assertFalse(bad_origin)
        self.assertIn("cross_site_origin", reason2)

        bad_host, reason3 = validate_csrf_headers(
            {"Host": "0.0.0.0:8425", "Origin": "http://127.0.0.1:8425"}, 8425
        )
        self.assertFalse(bad_host)
        self.assertIn("forbidden_host", reason3)

    def test_refuses_non_loopback_server_bind(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            coord = ControlPlaneCoordinator(AppConfig(), config_path=Path(tmp) / "c.toml")
            with self.assertRaises(ValueError):
                create_web_server(coord, host="0.0.0.0", port=0)


class CoordinatorTests(unittest.TestCase):
    def test_singleflight_coalesces_concurrent_triggers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            providers_path = root / "providers.json"
            _write_temp_providers(providers_path, ["opencode-zen/deepseek-v4.1-flash-free"])
            cfg = AppConfig(
                magpie=MagpieConfig(providers_path=str(providers_path)),
                storage=StorageConfig(
                    capability_table_path=str(root / "cap.json"),
                    backup_dir=str(root / "backups"),
                ),
            )

            calls = 0
            started = threading.Event()
            release = threading.Event()

            def slow_runner(c, dry_run=False, trigger_source="cli", on_event=None):
                nonlocal calls
                calls += 1
                started.set()
                release.wait(timeout=2)
                return CycleReport(
                    timestamp="2026-12-14T00:00:00Z",
                    discovered_count=10,
                    candidate_count=2,
                    alive_count=2,
                    desired_head="opencode-zen/deepseek-v4.1-flash-free",
                    desired_members=["opencode-zen/deepseek-v4.1-flash-free"],
                    written=False,
                    dry_run=dry_run,
                    backup_path=None,
                    capability_table_path=c.storage.capability_table_path,
                    post_verify_online=None,
                    trigger_source=trigger_source,
                )

            coord = ControlPlaneCoordinator(
                cfg, config_path=root / "model-pick.toml", runner=slow_runner
            )
            with ThreadPoolExecutor(max_workers=2) as pool:
                f1 = pool.submit(coord.trigger_cycle, True, "web_plan")
                self.assertTrue(started.wait(timeout=2))
                f2 = pool.submit(coord.trigger_cycle, True, "web_plan")
                time.sleep(0.05)
                release.set()
                r1 = f1.result(timeout=2)
                r2 = f2.result(timeout=2)

            self.assertEqual(calls, 1)
            self.assertNotEqual(r1.coalesced, r2.coalesced)

    def test_manual_cooldown_blocks_rapid_live_reconcile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            providers_path = root / "providers.json"
            _write_temp_providers(providers_path, ["opencode-zen/deepseek-v4.1-flash-free"])
            cfg = AppConfig(
                magpie=MagpieConfig(providers_path=str(providers_path)),
                storage=StorageConfig(
                    capability_table_path=str(root / "cap.json"),
                    backup_dir=str(root / "backups"),
                ),
                web=WebConfig(manual_cooldown_seconds=60),
            )

            def fake_runner(c, dry_run=False, trigger_source="cli", on_event=None):
                return CycleReport(
                    timestamp="2026-12-14T00:00:00Z",
                    discovered_count=1,
                    candidate_count=1,
                    alive_count=1,
                    desired_head="opencode-zen/deepseek-v4.1-flash-free",
                    desired_members=["opencode-zen/deepseek-v4.1-flash-free"],
                    written=False,
                    dry_run=dry_run,
                    backup_path=None,
                    capability_table_path=c.storage.capability_table_path,
                    post_verify_online=None,
                    trigger_source=trigger_source,
                )

            coord = ControlPlaneCoordinator(
                cfg, config_path=root / "model-pick.toml", runner=fake_runner
            )
            coord.trigger_cycle(dry_run=False, trigger_source="web_manual")
            with self.assertRaises(DebounceError):
                coord.trigger_cycle(dry_run=False, trigger_source="web_manual")

    def test_update_config_validates_etag_persists_toml_and_wakes_scheduler(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            providers_path = root / "providers.json"
            cfg_path = root / "model-pick.toml"
            _write_temp_providers(providers_path, ["opencode-zen/deepseek-v4.1-flash-free"])
            cfg = AppConfig(
                magpie=MagpieConfig(providers_path=str(providers_path), interval_hours=0.5),
                storage=StorageConfig(
                    capability_table_path=str(root / "cap.json"),
                    backup_dir=str(root / "backups"),
                    manual_order_db_path=str(root / "manual_order.db"),
                ),
            )
            coord = ControlPlaneCoordinator(cfg, config_path=cfg_path)
            coord._wake_event.clear()

            # Wrong ETag rejected
            with self.assertRaises(ConflictError):
                coord.update_config({"interval_hours": 2.0}, expected_etag='"stale"')

            # Valid ETag accepted, persisted, and wakes scheduler event
            state = coord.update_config(
                {
                    "interval_hours": 2.0,
                    "artificial_analysis_weight": 0.5,
                    "artificial_analysis_metric": "intelligence_index",
                    "terminal_bench_weight": 0.35,
                    "lmarena_webdev_weight": 0.15,
                },
                expected_etag="missing",
            )
            self.assertTrue(coord._wake_event.is_set())
            self.assertEqual(state["config"]["magpie"]["interval_hours"], 2.0)
            self.assertIsNotNone(state["scheduler"]["nextRunAt"])
            reloaded = load_config(cfg_path)
            self.assertEqual(reloaded.magpie.interval_hours, 2.0)
            self.assertEqual(reloaded.scoring.artificial_analysis.weight, 0.5)
            self.assertEqual(reloaded.scoring.terminal_bench.weight, 0.35)

            # Invalid interval rejected
            with self.assertRaises(ValueError):
                coord.update_config(
                    {"interval_hours": 0}, expected_etag=compute_file_etag(cfg_path)
                )

    def test_update_config_keeps_probe_upstream_proxy_when_patch_omits_it(self) -> None:
        """网页保存其他配置时，未被 patch 的代理设置必须原样保留（不能回落成空值）。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            providers_path = root / "providers.json"
            cfg_path = root / "model-pick.toml"
            _write_temp_providers(providers_path, ["opencode-zen/deepseek-v4.1-flash-free"])
            cfg = AppConfig(
                magpie=MagpieConfig(providers_path=str(providers_path), interval_hours=0.5),
                storage=StorageConfig(
                    capability_table_path=str(root / "cap.json"),
                    backup_dir=str(root / "backups"),
                    manual_order_db_path=str(root / "manual_order.db"),
                ),
                probe=ProbeConfig(upstream_proxy_host="127.0.0.1", upstream_proxy_port=7894),
            )
            coord = ControlPlaneCoordinator(cfg, config_path=cfg_path)
            state = coord.update_config({"interval_hours": 2.0}, expected_etag="missing")
            self.assertEqual(state["config"]["probe"]["upstreamProxyUrl"], "http://127.0.0.1:7894")
            reloaded = load_config(cfg_path)
            self.assertEqual(reloaded.probe.upstream_proxy_url, "http://127.0.0.1:7894")
            self.assertEqual(reloaded.magpie.interval_hours, 2.0)

            # 显式清空也能正确落盘（host 留空即回到环境变量模式）
            coord.update_config(
                {"upstream_proxy_host": "", "upstream_proxy_port": 0},
                expected_etag=compute_file_etag(cfg_path),
            )
            self.assertIsNone(load_config(cfg_path).probe.upstream_proxy_url)

    def test_manual_order_sqlite_store_and_set_unlock(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            providers_path = root / "providers.json"
            db_path = root / "manual_order.db"
            _write_temp_providers(
                providers_path,
                ["opencode-zen/deepseek-v4.1-flash-free", "openrouter/meta/muse-ember-1.1:free"],
            )
            cfg = AppConfig(
                magpie=MagpieConfig(providers_path=str(providers_path)),
                storage=StorageConfig(
                    capability_table_path=str(root / "cap.json"),
                    backup_dir=str(root / "backups"),
                    manual_order_db_path=str(db_path),
                ),
            )
            coord = ControlPlaneCoordinator(
                cfg,
                config_path=root / "model-pick.toml",
                verify_fn=lambda base, gid: (True, "ok"),
            )
            etag = compute_file_etag(providers_path)

            # Reject adding/removing members outside group
            with self.assertRaises(ValueError):
                coord.set_manual_order(["openrouter/meta/muse-ember-1.1:free"], expected_etag=etag)

            res = coord.set_manual_order(
                ["openrouter/meta/muse-ember-1.1:free", "opencode-zen/deepseek-v4.1-flash-free"],
                expected_etag=etag,
            )
            self.assertTrue(res["written"])
            self.assertTrue(res["locked"])
            stored = ManualOrderStore(db_path).load("free-loop")
            self.assertTrue(stored.locked)
            self.assertEqual(
                stored.ordered_members,
                ("openrouter/meta/muse-ember-1.1:free", "opencode-zen/deepseek-v4.1-flash-free"),
            )

            unlocked = coord.unlock_manual_order()
            self.assertFalse(unlocked["manualOrder"]["locked"])

            # When capability-table.json exists with ranks, unlocking immediately resorts providers.json
            Path(cfg.storage.capability_table_path).write_text(
                json.dumps(
                    {
                        "schemaVersion": 1,
                        "updatedAt": "2026-12-15T00:00:00Z",
                        "leaderboard_columns": {},
                        "hysteresis": {"current_head": "openrouter/meta/muse-ember-1.1:free", "pending_head": None, "consecutive_cycles": 0},
                        "models": [
                            {"id": "opencode-zen/deepseek-v4.1-flash-free", "rank": 1},
                            {"id": "openrouter/meta/muse-ember-1.1:free", "rank": 2},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            coord.set_manual_order(
                ["openrouter/meta/muse-ember-1.1:free", "opencode-zen/deepseek-v4.1-flash-free"],
                expected_etag=compute_file_etag(providers_path),
            )
            unlocked2 = coord.unlock_manual_order()
            self.assertEqual(
                unlocked2["group"]["currentMembers"],
                ["opencode-zen/deepseek-v4.1-flash-free", "openrouter/meta/muse-ember-1.1:free"],
            )

    def test_manual_score_override_resorts_unlocked_only_and_unlock_applies(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            providers_path = root / "providers.json"
            cap_path = root / "cap.json"
            _write_temp_providers(
                providers_path,
                ["openrouter/meta/muse-ember-1.1:free", "opencode-zen/deepseek-v4.1-flash-free"],
                text_members=["openrouter/meta/muse-ember-1.1:free", "opencode-zen/deepseek-v4.1-flash-free"],
            )
            cap_path.write_text(
                json.dumps(
                    {
                        "schemaVersion": 1,
                        "updatedAt": "2026-12-16T00:00:00Z",
                        "leaderboard_columns": {
                            "terminal_bench@4.1": {
                                "source": "terminal_bench",
                                "version": "4.1",
                                "fetchedAt": "2026-12-16T00:00:00Z",
                                "entriesCount": 2,
                                "maxRaw": 47.27,
                            }
                        },
                        "hysteresis_by_group": {
                            "free-loop": {"current_head": "openrouter/meta/muse-ember-1.1:free", "pending_head": None, "consecutive_cycles": 0},
                            "free-text-loop": {"current_head": "openrouter/meta/muse-ember-1.1:free", "pending_head": None, "consecutive_cycles": 0},
                        },
                        "models": [
                            {
                                "id": "openrouter/meta/muse-ember-1.1:free",
                                "eligibleGroups": ["free-loop", "free-text-loop"],
                                "ranksByGroup": {"free-loop": 1, "free-text-loop": 1},
                                "probeStatus": {"alive": True},
                                "score": 35.0,
                                "scoresByVersion": {
                                    "terminal_bench@4.1": {"source": "terminal_bench", "version": "4.1", "rawScore": 47.27, "normalizedScore": 100.0, "matchedName": "Muse Ember 1.1"}
                                },
                            },
                            {
                                "id": "opencode-zen/deepseek-v4.1-flash-free",
                                "eligibleGroups": ["free-loop", "free-text-loop"],
                                "ranksByGroup": {"free-loop": 2, "free-text-loop": 2},
                                "probeStatus": {"alive": True},
                                "score": 0.0,
                                "scoresByVersion": {},
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            cfg = AppConfig(
                magpie=MagpieConfig(providers_path=str(providers_path)),
                storage=StorageConfig(
                    capability_table_path=str(cap_path),
                    backup_dir=str(root / "backups"),
                    manual_order_db_path=str(root / "manual_order.db"),
                    manual_scores_path=str(root / "manual-scores.json"),
                ),
            )
            coord = ControlPlaneCoordinator(
                cfg,
                config_path=root / "model-pick.toml",
                verify_fn=lambda base, gid: (True, "ok"),
            )
            # Lock free-loop manually, leave free-text-loop unlocked
            coord.set_manual_order(
                ["openrouter/meta/muse-ember-1.1:free", "opencode-zen/deepseek-v4.1-flash-free"],
                expected_etag=compute_file_etag(providers_path),
                group_id="free-loop",
            )

            res = coord.update_manual_scores(
                {"modelId": "opencode-zen/deepseek-v4.1-flash-free", "scores": {"terminal_bench": 61.1}}
            )
            info = res["scoreUpdateResult"]
            self.assertEqual(info["updatedGroups"], ["free-text-loop"])
            self.assertEqual(info["skippedLockedGroups"], ["free-loop"])

            g_mm = next(g for g in res["groups"] if g["id"] == "free-loop")
            g_txt = next(g for g in res["groups"] if g["id"] == "free-text-loop")
            self.assertEqual(
                g_mm["currentMembers"],
                ["openrouter/meta/muse-ember-1.1:free", "opencode-zen/deepseek-v4.1-flash-free"],
            )
            self.assertEqual(
                g_txt["currentMembers"],
                ["opencode-zen/deepseek-v4.1-flash-free", "openrouter/meta/muse-ember-1.1:free"],
            )

            # Unlocking/resetting free-loop immediately applies the updated score ranking
            after_unlock = coord.unlock_manual_order(group_id="free-loop")
            g_mm_after = next(g for g in after_unlock["groups"] if g["id"] == "free-loop")
            self.assertEqual(
                g_mm_after["currentMembers"],
                ["opencode-zen/deepseek-v4.1-flash-free", "openrouter/meta/muse-ember-1.1:free"],
            )


class WebServerIntegrationTests(unittest.TestCase):
    def test_http_endpoints_config_plan_and_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            providers_path = root / "providers.json"
            backup_dir = root / "backups"
            backup_dir.mkdir(parents=True, exist_ok=True)
            cfg_path = root / "model-pick.toml"

            _write_temp_providers(
                providers_path,
                ["opencode-zen/deepseek-v4.1-flash-free", "openrouter/meta/muse-ember-1.1:free"],
            )
            # Create a pre-existing backup with old member list
            _write_temp_providers(backup_dir / "providers.json.20261214-010000.bak", ["openrouter/meta/muse-ember-1.1:free"])

            cfg = AppConfig(
                magpie=MagpieConfig(providers_path=str(providers_path), interval_hours=0.5),
                storage=StorageConfig(
                    capability_table_path=str(root / "cap.json"),
                    backup_dir=str(root / "backups"),
                    manual_order_db_path=str(root / "manual_order.db"),
                ),
                reconciliation=ReconcileConfig(head_hysteresis_cycles=2),
                web=WebConfig(host="127.0.0.1", port=0, manual_cooldown_seconds=0),
            )

            def fake_runner(c, dry_run=False, trigger_source="cli", on_event=None):
                if on_event:
                    on_event("cycle_started", {"dry_run": dry_run})
                return CycleReport(
                    timestamp="2026-12-14T08:00:00Z",
                    discovered_count=12,
                    candidate_count=3,
                    alive_count=2,
                    desired_head="opencode-zen/deepseek-v4.1-flash-free",
                    desired_members=[
                        "opencode-zen/deepseek-v4.1-flash-free",
                        "openrouter/meta/muse-ember-1.1:free",
                    ],
                    written=not dry_run,
                    dry_run=dry_run,
                    backup_path=None,
                    capability_table_path=c.storage.capability_table_path,
                    post_verify_online=True if not dry_run else None,
                    trigger_source=trigger_source,
                )

            coord = ControlPlaneCoordinator(
                cfg,
                config_path=cfg_path,
                runner=fake_runner,
                verify_fn=lambda base, gid: (True, "ok"),
            )
            server = create_web_server(coord, host="127.0.0.1", port=0)
            port = int(server.server_address[1])
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base_url = f"http://127.0.0.1:{port}"

            try:
                # 1. GET /
                with urllib.request.urlopen(f"{base_url}/", timeout=5) as resp:
                    html = resp.read().decode("utf-8")
                    self.assertEqual(resp.status, 200)
                    self.assertIn("model-pick", html)

                # 2. GET /api/state
                with urllib.request.urlopen(f"{base_url}/api/state", timeout=5) as resp:
                    state = json.loads(resp.read().decode("utf-8"))
                    cfg_etag = state["configMeta"]["etag"]
                    prov_etag = state["group"]["providersEtag"]

                # 3. CSRF block on POST without Origin
                req_bad = urllib.request.Request(f"{base_url}/api/plan", data=b"{}", method="POST")
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req_bad, timeout=5)
                self.assertEqual(ctx.exception.code, 403)
                ctx.exception.close()

                # 4. Valid POST /api/plan
                req_plan = urllib.request.Request(
                    f"{base_url}/api/plan",
                    data=b"{}",
                    headers={"Origin": base_url},
                    method="POST",
                )
                with urllib.request.urlopen(req_plan, timeout=5) as resp:
                    plan = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(plan["dry_run"])
                    self.assertEqual(plan["alive_count"], 2)

                # 5. PUT /api/config updates interval_hours, require_scored & group_patch
                req_cfg = urllib.request.Request(
                    f"{base_url}/api/config",
                    data=json.dumps(
                        {
                            "interval_hours": 1.5,
                            "require_scored": False,
                            "group_patch": {
                                "id": "free-text-loop",
                                "required_input_modality": "",
                                "exclude_input_modalities": ["image"],
                            },
                        }
                    ).encode("utf-8"),
                    headers={
                        "Origin": base_url,
                        "Content-Type": "application/json",
                        "If-Match": cfg_etag,
                    },
                    method="PUT",
                )
                with urllib.request.urlopen(req_cfg, timeout=5) as resp:
                    updated_state = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(updated_state["config"]["magpie"]["interval_hours"], 1.5)
                    self.assertFalse(updated_state["config"]["scoring"]["require_scored"])
                    txt_cfg = next(g for g in updated_state["config"]["groups"] if g["id"] == "free-text-loop")
                    self.assertEqual(txt_cfg["exclude_input_modalities"], ["image"])
                    self.assertEqual(len(updated_state["groups"]), 2)

                # 6. POST /api/run + SSE /api/events check
                req_run = urllib.request.Request(
                    f"{base_url}/api/run",
                    data=b"{}",
                    headers={"Origin": base_url},
                    method="POST",
                )
                with urllib.request.urlopen(req_run, timeout=5) as resp:
                    run_rep = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(run_rep["written"])
                    self.assertTrue(run_rep["postVerifyOnline"] if "postVerifyOnline" in run_rep else run_rep["post_verify_online"])

                with urllib.request.urlopen(f"{base_url}/api/events", timeout=5) as resp:
                    self.assertEqual(resp.status, 200)
                    first_line = resp.readline().decode("utf-8")
                    self.assertIn("event:", first_line)

                # 7. PUT /api/group/order + DELETE /api/group/order (for free-text-loop)
                cur_etag = updated_state["group"]["providersEtag"]
                req_ord = urllib.request.Request(
                    f"{base_url}/api/group/order",
                    data=json.dumps(
                        {
                            "groupId": "free-text-loop",
                            "members": [
                                "openrouter/meta/muse-ember-1.1:free",
                                "opencode-zen/deepseek-v4.1-flash-free",
                            ],
                        }
                    ).encode("utf-8"),
                    headers={
                        "Origin": base_url,
                        "Content-Type": "application/json",
                        "If-Match": cur_etag,
                    },
                    method="PUT",
                )
                with urllib.request.urlopen(req_ord, timeout=5) as resp:
                    ord_res = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(ord_res["groupId"], "free-text-loop")
                    self.assertTrue(ord_res["written"])
                    self.assertTrue(ord_res["locked"])
                    prov_etag = ord_res["providersEtag"]

                req_unlock = urllib.request.Request(
                    f"{base_url}/api/group/order?groupId=free-text-loop",
                    headers={"Origin": base_url},
                    method="DELETE",
                )
                with urllib.request.urlopen(req_unlock, timeout=5) as resp:
                    un_res = json.loads(resp.read().decode("utf-8"))
                    txt_grp = next(g for g in un_res["groups"] if g["id"] == "free-text-loop")
                    self.assertFalse(txt_grp["manualOrder"]["locked"])

                # 8. GET /api/backups + POST /api/rollback
                with urllib.request.urlopen(f"{base_url}/api/backups", timeout=5) as resp:
                    backups = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(len(backups["backups"]), 2)

                req_rb = urllib.request.Request(
                    f"{base_url}/api/rollback",
                    data=json.dumps({"backupName": "providers.json.20261214-010000.bak"}).encode("utf-8"),
                    headers={
                        "Origin": base_url,
                        "Content-Type": "application/json",
                        "If-Match": prov_etag,
                    },
                    method="POST",
                )
                with urllib.request.urlopen(req_rb, timeout=5) as resp:
                    rb = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(rb["postVerifyOnline"])
                    self.assertEqual(rb["restoredMembers"], ["openrouter/meta/muse-ember-1.1:free"])
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
