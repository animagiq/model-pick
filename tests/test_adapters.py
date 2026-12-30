"""Offline adapter and end-to-end pipeline tests using tmp_path and mock fixtures."""

from __future__ import annotations

import json
import ssl
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from model_pick.adapters.http import fetch_text

from model_pick.adapters.leaderboards import (
    parse_artificial_analysis_html,
    parse_lmarena_hf_rows,
    parse_terminal_bench_html,
)
from model_pick.adapters.magpie import probe_single_model, verify_group_online
from model_pick.adapters.manual_order import ManualOrderStore
from model_pick.adapters.storage import (
    atomic_update_providers_json,
    extract_group_members,
)
from model_pick.config import (
    AppConfig,
    DiscoveryConfig,
    GroupConfig,
    MagpieConfig,
    ProbeConfig,
    ReconcileConfig,
    StorageConfig,
)
from model_pick.domain.models import (
    CatalogModel,
    LeaderboardEntry,
    LeaderboardSnapshot,
    ManualOrderState,
)
from model_pick.pipeline import run_once


class LeaderboardParserTests(unittest.TestCase):
    def test_parse_terminal_bench_selects_latest_version_and_max_accuracy(self) -> None:
        html = (
            r'{"name":"4-0-0","title":"Terminal-Bench 4.0","rows":[{"rank":1,'
            r'"metadata":{"model_display":{"label":"Old Model"}},'
            r'"metrics":{"accuracy":40.0}}]}'
            r'{"name":"4-1-0","title":"Terminal-Bench 4.1","rows":['
            r'{"rank":1,"metadata":{"model_display":{"label":"DeepSeek V4.1 Flash"}},'
            r'"metrics":{"accuracy":62.5}},'
            r'{"rank":2,"metadata":{"model_display":{"label":"DeepSeek V4.1 Flash"}},'
            r'"metrics":{"accuracy":58.0}}'
            r']}'
        )
        snap = parse_terminal_bench_html(html, fetched_at="2026-12-14T00:00:00Z")
        self.assertEqual(snap.version, "4.1")
        self.assertEqual(len(snap.entries), 1)
        self.assertEqual(snap.entries[0].raw_score, 62.5)
        self.assertEqual(snap.entries[0].normalized_name, "deepseek-v4-1-flash")

    def test_parse_lmarena_hf_rows_filters_category_and_sets_date_version(self) -> None:
        rows = [
            {
                "row": {
                    "model_name": "Muse Ember 1.1",
                    "rating": 1500.0,
                    "rank": 5,
                    "category": "overall",
                    "leaderboard_publish_date": "2026-12-13",
                }
            },
            {
                "row": {
                    "model_name": "Muse Ember 1.1",
                    "rating": 1800.0,
                    "rank": 1,
                    "category": "webdev-react",
                    "leaderboard_publish_date": "2026-12-13",
                }
            },
        ]
        snap = parse_lmarena_hf_rows(rows, category="overall", fetched_at="2026-12-14T00:00:00Z")
        self.assertEqual(snap.version, "2026-12-13")
        self.assertEqual(len(snap.entries), 1)
        self.assertEqual(snap.entries[0].raw_score, 1500.0)

    def test_parse_artificial_analysis_html_extracts_intelligence_and_coding(self) -> None:
        html = (
            r'{"id":"1","release":{"slug":"muse-ember-1-1","name":"Muse Ember 1.1"},'
            r'"name":"Muse Ember 1.1 (Max)","intelligenceIndex":40.76,'
            r'"scores":{"terminalbench-4-1":0.54,"frontiercode-2-0":0.30}}'
            r'{"id":"2","release":{"slug":"muse-ember-1-1","name":"Muse Ember 1.1"},'
            r'"name":"Muse Ember 1.1 (Low)","intelligenceIndex":25.0,'
            r'"scores":{"terminalbench-4-1":0.20,"frontiercode-2-0":0.10}}'
        )
        snap_ii = parse_artificial_analysis_html(
            html, metric="intelligence_index", fetched_at="2026-12-14T09:00:00Z"
        )
        self.assertEqual(snap_ii.version, "intelligence_index")
        self.assertEqual(snap_ii.entries[0].normalized_name, "muse-ember-1-1")
        self.assertEqual(snap_ii.entries[0].raw_score, 40.76)

        snap_cm = parse_artificial_analysis_html(
            html, metric="coding_mean", fetched_at="2026-12-14T09:00:00Z"
        )
        self.assertEqual(snap_cm.version, "coding_mean")
        self.assertEqual(snap_cm.entries[0].raw_score, 42.0)


class ProbeProxyConfigTests(unittest.TestCase):
    def test_proxy_url_empty_when_host_blank(self) -> None:
        self.assertIsNone(ProbeConfig().upstream_proxy_url)
        self.assertIsNone(ProbeConfig(upstream_proxy_port=7894).upstream_proxy_url)

    def test_proxy_url_without_credentials(self) -> None:
        cfg = ProbeConfig(upstream_proxy_host="127.0.0.1", upstream_proxy_port=7894)
        self.assertEqual(cfg.upstream_proxy_url, "http://127.0.0.1:7894")

    def test_proxy_url_encodes_credentials(self) -> None:
        cfg = ProbeConfig(
            upstream_proxy_host="proxy.local",
            upstream_proxy_port=8080,
            upstream_proxy_username="user name",
            upstream_proxy_password="p@ss",
        )
        self.assertEqual(cfg.upstream_proxy_url, "http://user%20name:p%40ss@proxy.local:8080")

    def test_proxy_url_with_username_only(self) -> None:
        cfg = ProbeConfig(
            upstream_proxy_host="proxy.local",
            upstream_proxy_port=8080,
            upstream_proxy_username="user",
        )
        self.assertEqual(cfg.upstream_proxy_url, "http://user@proxy.local:8080")


class MagpieAdapterTests(unittest.TestCase):
    def _sample_model(self) -> CatalogModel:
        return CatalogModel(
            full_id="openrouter/nvidia/nemotron-3.5-super-vl:free",
            provider_id="openrouter",
            upstream_id="nvidia/nemotron-3.5-super-vl:free",
            canonical_id=None,
            display_name="NVIDIA Nemotron 3.5 Super VL (free)",
            model_type="chat",
            context_window=1000000,
            input_modalities=("text", "image"),
            output_modalities=("text",),
            supports_tools=True,
            supports_reasoning=True,
            supports_vision=True,
            prompt_price=0.0,
            completion_price=0.0,
        )

    def test_unticked_403_falls_back_to_upstream_probe_when_sync_enabled(self) -> None:
        calls: list[str] = []

        def fake_post(url: str, payload: dict, timeout: int, headers: dict | None):
            calls.append(url)
            if "127.0.0.1" in url:
                return 403, {"error": {"message": "not one of the models ticked for OpenRouter"}}
            return 200, {"choices": [{"message": {"content": "OK"}}]}

        providers_data = {
            "providers": [
                {
                    "id": "openrouter",
                    "chat": "https://openrouter.ai/api/v1",
                    "key": "sk-test-never-logged",
                    "models": ["meta/muse-ember-1.1:free"],
                }
            ]
        }
        res = probe_single_model(
            self._sample_model(),
            magpie_base_url="http://127.0.0.1:3425/v1",
            providers_data=providers_data,
            probe_cfg=ProbeConfig(),
            sync_provider_models=True,
            probed_at="2026-12-14T00:00:00Z",
            post_fn=fake_post,
        )
        self.assertTrue(res.alive)
        self.assertEqual(res.via, "upstream")
        self.assertEqual(len(calls), 2)

    def test_unticked_403_fallback_uses_explicit_proxy(self) -> None:
        """配置显式代理时兜底直连走该代理；经 magpie 网关的首个请求不带代理。"""
        from model_pick.adapters import magpie as magpie_mod

        seen_proxies: list[str | None] = []

        def recording_post(
            url: str,
            payload: dict,
            timeout: int = 15,
            headers: dict | None = None,
            proxy: str | None = None,
        ):
            seen_proxies.append(proxy)
            if "127.0.0.1" in url:
                return 403, {"error": {"message": "not one of the models ticked for OpenRouter"}}
            return 200, {"choices": [{"message": {"content": "OK"}}]}

        original_post_json = magpie_mod.post_json
        magpie_mod.post_json = recording_post
        try:
            res = probe_single_model(
                self._sample_model(),
                magpie_base_url="http://127.0.0.1:3425/v1",
                providers_data={
                    "providers": [
                        {
                            "id": "openrouter",
                            "chat": "https://openrouter.ai/api/v1",
                            "key": "sk-test-never-logged",
                        }
                    ]
                },
                probe_cfg=ProbeConfig(),
                sync_provider_models=True,
                probed_at="2026-12-16T00:00:00Z",
                post_fn=recording_post,
                upstream_proxy="http://127.0.0.1:7894",
            )
        finally:
            magpie_mod.post_json = original_post_json
        self.assertTrue(res.alive)
        self.assertEqual(res.via, "upstream")
        self.assertEqual(seen_proxies, [None, "http://127.0.0.1:7894"])

    def test_post_json_explicit_proxy_builds_proxy_handler(self) -> None:
        """显式代理走 ProxyHandler，从而不再读取 HTTP(S)_PROXY 环境变量。"""
        import urllib.request

        from model_pick.adapters import http as http_mod

        req = urllib.request.Request(
            "https://upstream.example/v1/chat/completions", method="POST", data=b"{}"
        )
        sentinel = object()
        with patch("urllib.request.build_opener") as build_opener:
            build_opener.return_value.open.return_value = sentinel
            out = http_mod._open_url(req, 5, "http://127.0.0.1:7894")
        self.assertIs(out, sentinel)
        handler = build_opener.call_args.args[0]
        self.assertIsInstance(handler, urllib.request.ProxyHandler)
        self.assertEqual(handler.proxies.get("https"), "http://127.0.0.1:7894")

    def test_verify_group_online(self) -> None:
        ok, msg = verify_group_online(
            "http://127.0.0.1:3425/v1",
            "free-loop",
            json_fetcher=lambda url, t: {"data": [{"id": "group/free-loop"}]},
        )
        self.assertTrue(ok)
        self.assertEqual(msg, "ok")

    def test_unconfigured_provider_rejected_without_http_probe(self) -> None:
        kilo_model = CatalogModel(
            full_id="kilo/meta/muse-ember-1.1:free",
            provider_id="kilo",
            upstream_id="meta/muse-ember-1.1:free",
            canonical_id=None,
            display_name="Muse Ember 1.1 (free)",
            model_type="chat",
            context_window=1048576,
            input_modalities=("text", "image"),
            output_modalities=("text",),
            supports_tools=True,
            supports_reasoning=True,
            supports_vision=True,
            prompt_price=0.0,
            completion_price=0.0,
        )
        called = False

        def fail_if_called(*args):
            nonlocal called
            called = True
            return 200, {}

        res = probe_single_model(
            kilo_model,
            magpie_base_url="http://127.0.0.1:3425/v1",
            providers_data={"providers": [{"id": "openrouter", "models": []}]},
            probe_cfg=ProbeConfig(),
            sync_provider_models=True,
            probed_at="2026-12-15T00:00:00Z",
            post_fn=fail_if_called,
        )
        self.assertFalse(res.alive)
        self.assertFalse(called)
        self.assertEqual(res.reason, "provider_not_configured_in_magpie:kilo")

    def test_kilo_catalog_discovery_enabled(self) -> None:
        from model_pick.adapters.catalogs import fetch_all_catalog_models

        seen_urls: list[str] = []

        def fake_json(url: str, timeout: int):
            seen_urls.append(url)
            if "kilo" in url:
                return {
                    "data": [
                        {
                            "id": "meta/muse-ember-1.1:free",
                            "name": "Meta: Muse Ember 1.1 (free)",
                            "context_length": 1048576,
                            "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
                            "pricing": {"prompt": "0", "completion": "0"},
                            "supported_parameters": ["tools"],
                        }
                    ]
                }
            return {"data": []}

        models, errs = fetch_all_catalog_models(DiscoveryConfig(kilo_enabled=True), json_fetcher=fake_json)
        self.assertEqual(errs, [])
        self.assertEqual(len(seen_urls), 3)
        self.assertEqual([m.full_id for m in models], ["kilo/meta/muse-ember-1.1:free"])


class AtomicStorageAndPipelineTests(unittest.TestCase):
    def test_atomic_update_preserves_utf8_chinese_and_group_fields(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            providers_path = root / "providers.json"
            backup_dir = root / "backups"
            original = {
                "providers": [
                    {"id": "openrouter", "models": ["meta/muse-ember-1.1:free"]},
                    {"id": "opencode-zen", "models": ["deepseek-v4.1-flash-free"]},
                ],
                "groups": [
                    {
                        "id": "free-loop",
                        "name": "免费切换",
                        "note": "free-loop",
                        "routing": "drain",
                        "context": 512000,
                        "members": ["opencode-zen/deepseek-v4.1-flash-free"],
                    }
                ],
            }
            providers_path.write_text(
                json.dumps(original, ensure_ascii=False, indent=2), encoding="utf-8"
            )

            backup_path = atomic_update_providers_json(
                providers_path=providers_path,
                backup_dir=backup_dir,
                group_id="free-loop",
                desired_members=(
                    "opencode-zen/deepseek-v4.1-flash-free",
                    "openrouter/nvidia/nemotron-3.5-super-vl:free",
                ),
                provider_ticks_to_add={"openrouter": ("nvidia/nemotron-3.5-super-vl:free",)},
            )
            self.assertTrue(backup_path.exists())
            updated = json.loads(providers_path.read_text(encoding="utf-8"))
            grp = updated["groups"][0]
            self.assertEqual(grp["name"], "免费切换")
            self.assertEqual(grp["routing"], "drain")
            self.assertEqual(grp["context"], 512000)
            self.assertEqual(
                extract_group_members(updated, "free-loop"),
                [
                    "opencode-zen/deepseek-v4.1-flash-free",
                    "openrouter/nvidia/nemotron-3.5-super-vl:free",
                ],
            )
            self.assertEqual(
                updated["providers"][0]["models"],
                ["meta/muse-ember-1.1:free", "nvidia/nemotron-3.5-super-vl:free"],
            )

    def test_run_once_end_to_end_with_mocks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            providers_path = root / "providers.json"
            cap_path = root / "capability-table.json"
            backup_dir = root / "backups"
            providers_path.write_text(
                json.dumps(
                    {
                        "providers": [
                            {"id": "openrouter", "models": ["meta/muse-ember-1.1:free"]},
                            {"id": "opencode-zen", "models": ["deepseek-v4.1-flash-free"]},
                        ],
                        "groups": [
                            {
                                "id": "free-loop",
                                "name": "免费切换",
                                "routing": "drain",
                                "members": ["openrouter/meta/muse-ember-1.1:free"],
                            }
                        ],
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )

            cfg = AppConfig(
                magpie=MagpieConfig(providers_path=str(providers_path)),
                storage=StorageConfig(
                    capability_table_path=str(cap_path),
                    backup_dir=str(backup_dir),
                    manual_order_db_path=str(root / "manual_order.db"),
                ),
                reconciliation=ReconcileConfig(head_hysteresis_cycles=2, sync_provider_models=True),
                groups=(GroupConfig(id="free-loop", label="free-loop", required_input_modality="image"),),
            )

            m1 = CatalogModel(
                full_id="opencode-zen/deepseek-v4.1-flash-free",
                provider_id="opencode-zen",
                upstream_id="deepseek-v4.1-flash-free",
                canonical_id=None,
                display_name="DeepSeek V4.1 Flash Free",
                model_type="chat",
                context_window=200000,
                input_modalities=("text", "image/png"),
                output_modalities=("text",),
                supports_tools=True,
                supports_reasoning=True,
                supports_vision=True,
                prompt_price=0.0,
                completion_price=0.0,
            )
            m2 = CatalogModel(
                full_id="openrouter/meta/muse-ember-1.1:free",
                provider_id="openrouter",
                upstream_id="meta/muse-ember-1.1:free",
                canonical_id=None,
                display_name="Meta: Muse Ember 1.1 (free)",
                model_type="chat",
                context_window=1048576,
                input_modalities=("text", "image"),
                output_modalities=("text",),
                supports_tools=True,
                supports_reasoning=True,
                supports_vision=True,
                prompt_price=0.0,
                completion_price=0.0,
            )
            tb_snap = LeaderboardSnapshot(
                source_id="terminal_bench",
                version="4.1",
                fetched_at="2026-12-14T00:00:00Z",
                entries=(LeaderboardEntry("DeepSeek V4.1 Flash", "deepseek-v4-1-flash", 70.0, 1),),
            )
            lm_snap = LeaderboardSnapshot(
                source_id="lmarena_webdev",
                version="2026-12-13",
                fetched_at="2026-12-14T00:00:00Z",
                entries=(LeaderboardEntry("DeepSeek V4.1 Flash", "deepseek-v4-1-flash", 1800.0, 1),),
            )

            with (
                patch("model_pick.pipeline.fetch_all_catalog_models", return_value=([m1, m2], [])),
                patch("model_pick.pipeline.fetch_terminal_bench", return_value=tb_snap),
                patch("model_pick.pipeline.fetch_lmarena_webdev", return_value=lm_snap),
                patch("model_pick.pipeline.fetch_artificial_analysis", return_value=LeaderboardSnapshot(
                    source_id="artificial_analysis",
                    version="intelligence_index@2026-12-14",
                    fetched_at="2026-12-14T00:00:00Z",
                    entries=(
                        LeaderboardEntry("DeepSeek V4.1 Flash", "deepseek-v4-1-flash", 32.4, 1),
                        LeaderboardEntry("Muse Ember 1.1", "muse-ember-1-1", 15.0, 2),
                    ),
                )),
                patch(
                    "model_pick.pipeline.probe_candidates",
                    return_value={
                        m1.full_id: unittest.mock.MagicMock(
                            full_id=m1.full_id, alive=True, status_code=200, reason="ok", probed_at="2026-12-14T00:00:00Z", via="magpie"
                        ),
                        m2.full_id: unittest.mock.MagicMock(
                            full_id=m2.full_id, alive=True, status_code=200, reason="ok", probed_at="2026-12-14T00:00:00Z", via="magpie"
                        ),
                    },
                ),
                patch("model_pick.pipeline.verify_groups_online", return_value=(True, "ok")),
            ):
                # Cycle 1: m1 ranks #1, current head is m2 -> hysteresis holds m2 at head, adds m1 as #2
                rep1 = run_once(cfg, dry_run=False)
                self.assertTrue(rep1.written)
                self.assertEqual(rep1.desired_head, m2.full_id)
                self.assertEqual(rep1.desired_members, [m2.full_id, m1.full_id])

                # Cycle 2: m1 ranks #1 again -> hysteresis triggers head switch to m1!
                rep2 = run_once(cfg, dry_run=False)
                self.assertTrue(rep2.written)
                self.assertEqual(rep2.desired_head, m1.full_id)
                self.assertEqual(rep2.desired_members, [m1.full_id, m2.full_id])

                # Cycle 3: identical -> idempotent skip!
                rep3 = run_once(cfg, dry_run=False)
                self.assertFalse(rep3.written)
                self.assertTrue(cap_path.exists())

                # Cycle 4: lock manual order [m2, m1], then m2 fails probe -> m2 pruned from providers.json and SQLite
                store = ManualOrderStore(Path(cfg.storage.manual_order_db_path))
                store.save(
                    "free-loop",
                    ManualOrderState(locked=True, ordered_members=(m2.full_id, m1.full_id)),
                    updated_at="2026-12-14T00:00:00Z",
                )
                with patch(
                    "model_pick.pipeline.probe_candidates",
                    return_value={
                        m1.full_id: unittest.mock.MagicMock(
                            full_id=m1.full_id, alive=True, status_code=200, reason="ok", probed_at="2026-12-14T00:01:00Z", via="magpie"
                        ),
                        m2.full_id: unittest.mock.MagicMock(
                            full_id=m2.full_id, alive=False, status_code=429, reason="http_429", probed_at="2026-12-14T00:01:00Z", via="magpie"
                        ),
                    },
                ):
                    rep4 = run_once(cfg, dry_run=False)
                self.assertTrue(rep4.written)
                self.assertTrue(rep4.manual_order_locked)
                self.assertEqual(rep4.desired_members, [m1.full_id])
                self.assertEqual(store.load("free-loop").ordered_members, (m1.full_id,))

    def test_multi_group_run_once_routes_text_only_to_free_text_loop(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            providers_path = root / "providers.json"
            cap_path = root / "capability-table.json"
            providers_path.write_text(
                json.dumps(
                    {
                        "providers": [
                            {"id": "openrouter", "models": ["meta/muse-ember-1.1:free", "z-ai/glm-5.3:free"]},
                        ],
                        "groups": [
                            {"id": "free-loop", "routing": "drain", "members": ["openrouter/meta/muse-ember-1.1:free"]},
                            {"id": "free-text-loop", "members": []},
                        ],
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            cfg = AppConfig(
                magpie=MagpieConfig(providers_path=str(providers_path)),
                storage=StorageConfig(
                    capability_table_path=str(cap_path),
                    backup_dir=str(root / "backups"),
                    manual_order_db_path=str(root / "manual_order.db"),
                ),
            )
            m_mm = CatalogModel(
                full_id="openrouter/meta/muse-ember-1.1:free",
                provider_id="openrouter",
                upstream_id="meta/muse-ember-1.1:free",
                canonical_id=None,
                display_name="Muse Ember 1.1",
                model_type="chat",
                context_window=1048576,
                input_modalities=("text", "image"),
                output_modalities=("text",),
                supports_tools=True,
                supports_reasoning=True,
                supports_vision=True,
                prompt_price=0.0,
                completion_price=0.0,
            )
            m_txt = CatalogModel(
                full_id="openrouter/z-ai/glm-5.3:free",
                provider_id="openrouter",
                upstream_id="z-ai/glm-5.3:free",
                canonical_id=None,
                display_name="GLM 5.3 (free)",
                model_type="chat",
                context_window=1048576,
                input_modalities=("text",),
                output_modalities=("text",),
                supports_tools=True,
                supports_reasoning=True,
                supports_vision=False,
                prompt_price=0.0,
                completion_price=0.0,
            )
            m_unscored = CatalogModel(
                full_id="openrouter/test/unscored-text:free",
                provider_id="openrouter",
                upstream_id="test/unscored-text:free",
                canonical_id=None,
                display_name="Unscored Text",
                model_type="chat",
                context_window=256000,
                input_modalities=("text",),
                output_modalities=("text",),
                supports_tools=True,
                supports_reasoning=True,
                supports_vision=False,
                prompt_price=0.0,
                completion_price=0.0,
            )
            aa_snap = LeaderboardSnapshot(
                source_id="artificial_analysis",
                version="intelligence_index@2026-12-15",
                fetched_at="2026-12-15T00:00:00Z",
                entries=(
                    LeaderboardEntry("Muse Ember 1.1", "muse-ember-1-1", 40.76, 1),
                    LeaderboardEntry("GLM 5.3", "glm-5-3", 32.0, 2),
                ),
            )
            with (
                patch("model_pick.pipeline.fetch_all_catalog_models", return_value=([m_mm, m_txt, m_unscored], [])),
                patch("model_pick.pipeline.fetch_terminal_bench", side_effect=RuntimeError("skip")),
                patch("model_pick.pipeline.fetch_lmarena_webdev", side_effect=RuntimeError("skip")),
                patch("model_pick.pipeline.fetch_artificial_analysis", return_value=aa_snap),
                patch(
                    "model_pick.pipeline.probe_candidates",
                    return_value={
                        m_mm.full_id: unittest.mock.MagicMock(
                            full_id=m_mm.full_id, alive=True, status_code=200, reason="ok", probed_at="2026-12-15T00:00:00Z", via="magpie"
                        ),
                        m_txt.full_id: unittest.mock.MagicMock(
                            full_id=m_txt.full_id, alive=True, status_code=200, reason="ok", probed_at="2026-12-15T00:00:00Z", via="magpie"
                        ),
                    },
                ) as mock_probe,
                patch("model_pick.pipeline.verify_groups_online", return_value=(True, "ok")),
            ):
                rep = run_once(cfg, dry_run=False)

            self.assertTrue(rep.written)
            probed_ids = [m.full_id for m in mock_probe.call_args.args[0]]
            self.assertEqual(probed_ids, [m_mm.full_id, m_txt.full_id])
            self.assertEqual(rep.groups["free-loop"]["desiredMembers"], [m_mm.full_id])
            self.assertEqual(rep.groups["free-text-loop"]["desiredMembers"], [m_txt.full_id])
            cap = json.loads(cap_path.read_text(encoding="utf-8"))
            by_id = {x["id"]: x for x in cap["models"]}
            self.assertEqual(by_id[m_mm.full_id]["eligibleGroups"], ["free-loop"])
            self.assertEqual(by_id[m_txt.full_id]["eligibleGroups"], ["free-text-loop"])
            self.assertEqual(by_id[m_unscored.full_id]["eligibleGroups"], [])
            self.assertEqual(by_id[m_unscored.full_id]["probeStatus"]["reason"], "skipped_unscored")

    def test_fetch_text_retries_once_on_transient_ssl_eof_and_succeeds(self) -> None:
        sleeps: list[float] = []

        class _FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def read(self) -> bytes:
                return b"ok-body"

        ssl_err = urllib.error.URLError(ssl.SSLEOFError("EOF occurred in violation of protocol"))
        with patch("urllib.request.urlopen", side_effect=[ssl_err, _FakeResp()]) as mock_open:
            body = fetch_text("https://example.com/models", sleep_fn=sleeps.append)

        self.assertEqual(body, "ok-body")
        self.assertEqual(mock_open.call_count, 2)
        self.assertEqual(sleeps, [0.5])

    def test_fetch_text_does_not_retry_on_http_error(self) -> None:
        sleeps: list[float] = []
        http_err = urllib.error.HTTPError(
            "https://example.com/models", 502, "Bad Gateway", hdrs=None, fp=None
        )
        with patch("urllib.request.urlopen", side_effect=http_err) as mock_open:
            with self.assertRaises(urllib.error.HTTPError):
                fetch_text("https://example.com/models", sleep_fn=sleeps.append)

        self.assertEqual(mock_open.call_count, 1)
        self.assertEqual(sleeps, [])

    def test_run_once_preserves_previous_capability_table_when_discovery_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            providers_path = root / "providers.json"
            cap_path = root / "capability-table.json"
            providers_path.write_text(
                json.dumps(
                    {
                        "providers": [{"id": "openrouter", "models": ["meta/muse-ember-1.1:free"]}],
                        "groups": [
                            {"id": "free-loop", "routing": "drain", "members": ["openrouter/meta/muse-ember-1.1:free"]},
                            {"id": "free-text-loop", "members": []},
                        ],
                    },
                    ensure_ascii=False,
                    indent=2,
                ),
                encoding="utf-8",
            )
            prev_cap = {
                "schemaVersion": 1,
                "updatedAt": "2026-12-15T04:09:30Z",
                "leaderboard_columns": {},
                "hysteresis": {"current_head": "openrouter/meta/muse-ember-1.1:free", "pending_head": None, "consecutive_cycles": 0},
                "hysteresis_by_group": {},
                "models": [
                    {
                        "id": "openrouter/meta/muse-ember-1.1:free",
                        "source": "openrouter",
                        "probeStatus": {"alive": True, "statusCode": 200, "reason": "ok"},
                        "score": 54.7017,
                        "rank": 1,
                    }
                ],
            }
            prev_cap_text = json.dumps(prev_cap, ensure_ascii=False, indent=2)
            cap_path.write_text(prev_cap_text, encoding="utf-8")

            cfg = AppConfig(
                magpie=MagpieConfig(providers_path=str(providers_path)),
                storage=StorageConfig(
                    capability_table_path=str(cap_path),
                    backup_dir=str(root / "backups"),
                    manual_order_db_path=str(root / "manual_order.db"),
                ),
            )
            with (
                patch(
                    "model_pick.pipeline.fetch_all_catalog_models",
                    return_value=(
                        [],
                        ["catalog:openrouter:eof", "catalog:opencode-zen:eof", "catalog:kilo:eof"],
                    ),
                ),
                patch("model_pick.pipeline.fetch_terminal_bench", side_effect=RuntimeError("eof")),
                patch("model_pick.pipeline.fetch_lmarena_webdev", side_effect=RuntimeError("eof")),
                patch("model_pick.pipeline.fetch_artificial_analysis", side_effect=RuntimeError("eof")),
            ):
                rep = run_once(cfg, dry_run=False)

            self.assertEqual(rep.discovered_count, 0)
            self.assertFalse(rep.written)
            self.assertIn("capability_table:discovery_empty_preserving_previous", rep.failures)
            self.assertEqual(cap_path.read_text(encoding="utf-8"), prev_cap_text)


if __name__ == "__main__":
    unittest.main()
