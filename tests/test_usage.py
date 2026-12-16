"""Unit and HTTP integration tests for free-group daily usage & official CNY billing."""

from __future__ import annotations

import gzip
import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path
from unittest.mock import patch

from model_pick.adapters.usage import (
    list_available_usage_dates,
    load_routing_usage_records,
    parse_deepseek_pricing_html,
)
from model_pick.config import AppConfig, MagpieConfig, StorageConfig, UsageConfig, WebConfig
from model_pick.domain.usage import (
    OfficialPriceRule,
    aggregate_daily_usage,
    canonical_usage_key,
    is_deepseek_peak_bj,
)
from model_pick.runtime import ControlPlaneCoordinator
from model_pick.web.server import create_web_server

_DEEPSEEK_SAMPLE_HTML = """
<div>
  <p>百万tokens输入 （缓存命中） 空闲时段 0.02元 0.15元 高峰时段 0.04元 0.30元</p>
  <p>百万tokens输入 （缓存未命中） 空闲时段 1元 4.5元 高峰时段 2元 9.0元</p>
  <p>百万tokens输出 空闲时段 4元 13.5元 高峰时段 8元 27.0元</p>
</div>
"""


class UsageDomainAndAdapterTests(unittest.TestCase):
    def test_deepseek_pricing_parser_and_bj_peak_schedule(self) -> None:
        rules = {r.canonical_key: r for r in parse_deepseek_pricing_html(_DEEPSEEK_SAMPLE_HTML)}
        self.assertIn("deepseek-v4-1-flash", rules)
        flash = rules["deepseek-v4-1-flash"]
        self.assertEqual(flash.input_per_1m, 2.0)
        self.assertEqual(flash.cache_read_per_1m, 0.04)
        self.assertEqual(flash.output_per_1m, 8.0)
        self.assertEqual(flash.offpeak_input_per_1m, 1.0)
        self.assertEqual(flash.offpeak_cache_read_per_1m, 0.02)
        self.assertEqual(flash.offpeak_output_per_1m, 4.0)

        # 2026-12-15 is Tuesday: 10:30 is peak, 12:30 is off-peak, 00:54 is off-peak
        self.assertTrue(is_deepseek_peak_bj("2026-12-15T10:30:00.1234567+08:00"))
        self.assertFalse(is_deepseek_peak_bj("2026-12-15T12:30:00+08:00"))
        self.assertFalse(is_deepseek_peak_bj("2026-12-15T00:54:22.6374691+08:00"))
        # 2026-12-13 is Sunday: always off-peak
        self.assertFalse(is_deepseek_peak_bj("2026-12-13T10:30:00+08:00"))

    def test_aggregate_merges_channels_filters_non_free_groups_and_calculates_cny(self) -> None:
        rules = {r.canonical_key: r for r in parse_deepseek_pricing_html(_DEEPSEEK_SAMPLE_HTML)}
        rules["muse-ember-1-1"] = OfficialPriceRule(
            canonical_key="muse-ember-1-1",
            display_name="Muse Ember 1.1",
            vendor="Meta",
            currency="USD",
            input_per_1m=0.5,
            cache_read_per_1m=0.1,
            output_per_1m=2.0,
        )
        rules["solar-mini-4-5"] = OfficialPriceRule(
            canonical_key="solar-mini-4-5",
            display_name="Solar Mini 4.5",
            vendor="Upstage",
            is_free=True,
        )

        records = [
            # Free group call -> DeepSeek off-peak (00:54)
            {
                "time": "2026-12-15T00:54:00+08:00",
                "agent": "pi",
                "model": "group/free-loop",
                "usage": [
                    {
                        "provider": "opencode-zen",
                        "model": "deepseek-v4.1-flash-free",
                        "in": 1_000_000,
                        "cache_read": 1_000_000,
                        "out": 500_000,
                    }
                ],
            },
            # Probe call -> included! DeepSeek peak (10:30)
            {
                "time": "2026-12-15T10:30:00+08:00",
                "agent": "model-pick",
                "model": "opencode-zen/deepseek-v4.1-flash-free",
                "usage": [
                    {
                        "provider": "opencode-zen",
                        "model": "deepseek-v4.1-flash-free",
                        "in": 500_000,
                        "cache_read": 0,
                        "out": 0,
                    }
                ],
            },
            # Two channels of Muse Ember 1.1 -> merged!
            {
                "time": "2026-12-15T11:00:00+08:00",
                "agent": "pi",
                "model": "group/free-loop",
                "usage": [
                    {"provider": "opencode-zen", "model": "muse-ember-1.1-free", "in": 1_000_000, "out": 0},
                    {"provider": "kilo", "model": "meta/muse-ember-1.1:free", "in": 0, "out": 500_000},
                ],
            },
            # Official free model -> ¥0
            {
                "time": "2026-12-15T11:05:00+08:00",
                "agent": "pi",
                "model": "group/free-text-loop",
                "usage": [
                    {"provider": "kilo", "model": "upstage/solar-mini-4-5-free", "in": 100_000, "out": 20_000}
                ],
            },
            # Paid model / non-free group -> MUST be excluded!
            {
                "time": "2026-12-15T11:10:00+08:00",
                "agent": "pi",
                "model": "codex/gpt-6.3",
                "usage": [
                    {"provider": "codex", "model": "gpt-6.3", "in": 9_999_999, "out": 9_999_999}
                ],
            },
        ]

        res = aggregate_daily_usage(
            records=records,
            target_date="2026-12-15",
            price_rules=rules,
            usd_to_cny=7.2,
            group_models=("group/free-loop", "group/free-text-loop"),
            include_probes=True,
        )
        self.assertEqual(res["summary"]["matchedRequests"], 4)
        self.assertEqual(res["summary"]["totalProbeCalls"], 1)
        by_key = {m["canonicalKey"]: m for m in res["models"]}
        self.assertNotIn("gpt-6-3", by_key)

        # DeepSeek cost: offpeak (1*1 + 1*0.02 + 0.5*4 = 3.02 CNY) + peak (0.5*2 = 1.0 CNY) = 4.02 CNY
        ds = by_key["deepseek-v4-1-flash"]
        self.assertAlmostEqual(ds["costCny"], 4.02, places=6)
        self.assertEqual(ds["probeCalls"], 1)

        # Muse Ember merged cost: (1*0.5 + 0.5*2.0) USD * 7.2 = 1.5 * 7.2 = 10.8 CNY
        me = by_key["muse-ember-1-1"]
        self.assertEqual(me["calls"], 2)
        self.assertEqual(len(me["channels"]), 2)
        self.assertAlmostEqual(me["costCny"], 10.8, places=6)

        # Official free model
        sm = by_key["solar-mini-4-5"]
        self.assertEqual(sm["costCny"], 0.0)
        self.assertAlmostEqual(res["summary"]["totalCostCny"], 14.82, places=6)

    def test_routing_dir_reads_jsonl_and_gz(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            rdir = Path(tmp)
            (rdir / "2026-12-15.jsonl").write_text(
                json.dumps({"model": "group/free-loop", "usage": [{"provider": "kilo", "model": "m1", "in": 10, "out": 5}]})
                + "\n{broken-trailing-line\n",
                encoding="utf-8",
            )
            with gzip.open(rdir / "2026-12-14.jsonl.gz", "wt", encoding="utf-8") as gz:
                gz.write(
                    json.dumps({"model": "group/free-text-loop", "usage": [{"provider": "kilo", "model": "m2", "in": 20, "out": 5}]})
                    + "\n"
                )
            self.assertEqual(list_available_usage_dates(rdir), ["2026-12-15", "2026-12-14"])
            self.assertEqual(len(load_routing_usage_records(rdir, "2026-12-15")), 1)
            self.assertEqual(len(load_routing_usage_records(rdir, "2026-12-14")), 1)
            self.assertEqual(canonical_usage_key("opencode-zen", "deepseek-flash"), "deepseek-v4-1-flash")


class UsageWebApiTests(unittest.TestCase):
    def test_usage_http_endpoints_and_pricing_override(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            rdir = root / "routing"
            rdir.mkdir()
            (rdir / "2026-12-15.jsonl").write_text(
                json.dumps(
                    {
                        "time": "2026-12-15T10:00:00+08:00",
                        "agent": "pi",
                        "model": "group/free-text-loop",
                        "usage": [{"provider": "kilo", "model": "upstage/solar-mini-4-5-free", "in": 1_000_000, "out": 0}],
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            providers_path = root / "providers.json"
            providers_path.write_text(
                json.dumps({"providers": [], "groups": [{"id": "free-loop", "members": []}, {"id": "free-text-loop", "members": []}]}),
                encoding="utf-8",
            )
            cfg = AppConfig(
                magpie=MagpieConfig(providers_path=str(providers_path)),
                storage=StorageConfig(
                    capability_table_path=str(root / "cap.json"),
                    backup_dir=str(root / "backups"),
                    manual_order_db_path=str(root / "manual.db"),
                ),
                web=WebConfig(host="127.0.0.1", port=0),
                usage=UsageConfig(
                    routing_dir=str(rdir),
                    pricing_path=str(root / "official-pricing.json"),
                    usd_to_cny=7.2,
                ),
            )
            coord = ControlPlaneCoordinator(cfg, config_path=root / "model-pick.toml")
            server = create_web_server(coord, host="127.0.0.1", port=0)
            port = int(server.server_address[1])
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base_url = f"http://127.0.0.1:{port}"
            try:
                with patch(
                    "model_pick.runtime.fetch_deepseek_official_pricing",
                    return_value=parse_deepseek_pricing_html(_DEEPSEEK_SAMPLE_HTML),
                ):
                    with urllib.request.urlopen(f"{base_url}/api/usage?date=2026-12-15", timeout=5) as resp:
                        u1 = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(u1["summary"]["unpricedCount"], 1)

                    req_put = urllib.request.Request(
                        f"{base_url}/api/usage/pricing",
                        data=json.dumps(
                            {
                                "date": "2026-12-15",
                                "canonicalKey": "solar-mini-4-5",
                                "displayName": "Solar Mini 4.5",
                                "vendor": "Upstage",
                                "currency": "USD",
                                "inputPer1M": 0.2,
                                "cacheReadPer1M": 0.0,
                                "outputPer1M": 0.8,
                                "isFree": False,
                            }
                        ).encode("utf-8"),
                        headers={"Origin": base_url, "Content-Type": "application/json"},
                        method="PUT",
                    )
                    with urllib.request.urlopen(req_put, timeout=5) as resp:
                        u2 = json.loads(resp.read().decode("utf-8"))
                    self.assertEqual(u2["summary"]["unpricedCount"], 0)
                    self.assertAlmostEqual(u2["summary"]["totalCostCny"], 1.44, places=6)
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
