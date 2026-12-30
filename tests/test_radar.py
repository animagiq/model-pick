"""Offline unit and HTTP integration tests for the Dual-Source Free-Channel Radar."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from unittest.mock import patch

from model_pick.adapters.magpie import probe_upstream_direct
from model_pick.adapters.storage import (
    atomic_remove_provider,
    atomic_upsert_provider,
    compute_file_etag,
)
from model_pick.config import (
    AppConfig,
    MagpieConfig,
    RadarConfig,
    StorageConfig,
    WebConfig,
)
from model_pick.domain.models import LeaderboardEntry, LeaderboardSnapshot, ProbeResult
from model_pick.domain.radar import (
    annotate_radar_with_local_state,
    merge_radar_sources,
    parse_awesome_readme,
    parse_free_llm_provider,
)
from model_pick.runtime import ControlPlaneCoordinator
from model_pick.web.server import create_web_server

_SAMPLE_FREE_LLM_GOOGLE = {
    "id": "google-ai-studio",
    "name": "Google AI Studio",
    "description": "Gemini API free tier.",
    "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
    "signup_url": "https://aistudio.google.com/apikey",
    "website_url": "https://aistudio.google.com",
    "last_verified": "2026-12-01",
    "tags": ["openai-compatible"],
    "geo_restrictions": [],
    "quota_note": "No credit card required.",
    "pricing_note": "Free tier available.",
    "models": [
        {
            "id": "gemini-2.5-flash",
            "name": "Gemini 2.5 Flash",
            "context_window": "1M",
            "modalities": ["text", "vision"],
            "rpm": 15,
            "tpm": None,
            "status": "active",
        }
    ],
}

_SAMPLE_FREE_LLM_ZHIPU = {
    "id": "bigmodel",
    "name": "BigModel (Zhipu)",
    "description": "Zhipu free models.",
    "base_url": "https://open.bigmodel.cn/api/paas/v4",
    "signup_url": "https://open.bigmodel.cn/usercenter/apikeys",
    "website_url": "https://open.bigmodel.cn",
    "last_verified": "2026-12-01",
    "tags": ["china-available"],
    "quota_note": "",
    "pricing_note": "",
    "models": [
        {
            "id": "glm-4.5-flash",
            "name": "GLM 4.5 Flash",
            "context_window": "128K",
            "modalities": ["text"],
            "rpm": None,
            "tpm": None,
            "status": "active",
        }
    ],
}

_SAMPLE_AWESOME_MD = """
| Provider | Models | Access | Max Ctx | Modalities | Guide | API Key |
| :--- | :---: | :--- | :---: | :--- | :---: | :---: |
| [Google Gemini](#google-gemini) | 15 | No card | 1M | Text, Img | <a href="https://freellm.net/providers/google-gemini">Guide →</a> | <a href="https://aistudio.google.com/apikey">Get Key →</a> |
| [Z AI (Zhipu AI)](#z-ai-zhipu-ai) | 4 | Phone verify | 200K | Text, Img | <a href="https://freellm.net/providers/z-ai">Guide →</a> | <a href="https://open.bigmodel.cn/apikey">Get Key →</a> |
| [Acme Paid Card](#acme-paid-card) | 2 | Card required | 128K | Text | <a href="https://example.com/guide">Guide →</a> | <a href="https://example.com/keys">Get Key →</a> |

<a id="google-gemini"></a>

### Google Gemini

Gemini free tier.

Base URL: `https://generativelanguage.googleapis.com/v1beta/openai` · <a href="https://aistudio.google.com/apikey">获取 API Key →</a>

| Model ID | Context | Max Output | Modality | Rate Limit |
| :--- | :---: | :---: | :--- | :--- |
| <a href="https://example.com"><code>gemini-2.5-flash</code></a> | 1M | 64K | Text, Img | 15 RPM |
| <a href="https://example.com"><code>gemini-2.5-pro</code></a> | 1M | 64K | Text, Img | 5 RPM |

<a id="z-ai-zhipu-ai"></a>

### Z AI (Zhipu AI)

Zhipu free models.

- **CN:** `https://open.bigmodel.cn/api/paas/v4` · <a href="https://open.bigmodel.cn/apikey">获取 API Key →</a>

| Model ID | Context | Max Output | Modality | Rate Limit |
| :--- | :---: | :---: | :--- | :--- |
| <a href="https://example.com"><code>glm-4.5-flash</code></a> | 128K | 16K | Text | - |

<a id="acme-paid-card"></a>

### Acme Paid Card

Paid card verification required.

Base URL: `https://api.acme.example/v1` · <a href="https://example.com/keys">获取 API Key →</a>
"""


def _write_temp_providers(path: Path) -> None:
    path.write_text(
        json.dumps(
            {
                "providers": [
                    {
                        "id": "google",
                        "name": "Google Gemini",
                        "chat": "https://generativelanguage.googleapis.com/v1beta/openai",
                        "key": "sk-super-secret-google-key",
                        "models": ["gemini-2.5-flash"],
                        "pickedFrom": ["gemini-2.5-flash"],
                    },
                    {
                        "id": "openrouter",
                        "name": "OpenRouter",
                        "chat": "https://openrouter.ai/api/v1",
                        "key": "sk-or-secret",
                        "models": ["meta/muse-ember-1.1:free"],
                    },
                ],
                "groups": [
                    {
                        "id": "free-loop",
                        "name": "免费切换",
                        "routing": "drain",
                        "context": 512000,
                        "members": ["google/gemini-2.5-flash"],
                    },
                    {
                        "id": "free-text-loop",
                        "name": "纯文本",
                        "members": ["openrouter/meta/muse-ember-1.1:free"],
                    },
                ],
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )


class RadarDomainTests(unittest.TestCase):
    def test_parse_free_llm_and_awesome_readme_and_merge(self) -> None:
        f_list = [
            parse_free_llm_provider(_SAMPLE_FREE_LLM_GOOGLE),
            parse_free_llm_provider(_SAMPLE_FREE_LLM_ZHIPU),
        ]
        a_list = parse_awesome_readme(_SAMPLE_AWESOME_MD)
        merged = merge_radar_sources(f_list, a_list)

        by_id = {p["id"]: p for p in merged}
        self.assertEqual(set(by_id.keys()), {"google-gemini", "z-ai-zhipu-ai", "acme-paid-card"})

        google = by_id["google-gemini"]
        self.assertEqual(sorted(google["sources"]), ["awesome-freellm-apis", "xinrui-z/free-llm"])
        self.assertEqual(google["upstreamCardStatus"], "no_card")
        self.assertEqual({m["id"] for m in google["models"]}, {"gemini-2.5-flash", "gemini-2.5-pro"})

        zhipu = by_id["z-ai-zhipu-ai"]
        self.assertEqual(zhipu["upstreamCardStatus"], "no_card")
        self.assertEqual(zhipu["upstreamAccessLabel"], "Phone verify")
        self.assertEqual(zhipu["baseUrl"], "https://open.bigmodel.cn/api/paas/v4")

        acme = by_id["acme-paid-card"]
        self.assertEqual(acme["upstreamCardStatus"], "card_required")

    def test_annotate_highlights_connected_by_host_and_alias_and_card_override(self) -> None:
        merged = merge_radar_sources(
            [parse_free_llm_provider(_SAMPLE_FREE_LLM_GOOGLE), parse_free_llm_provider(_SAMPLE_FREE_LLM_ZHIPU)],
            parse_awesome_readme(_SAMPLE_AWESOME_MD),
        )
        with tempfile.TemporaryDirectory() as tmp:
            p_path = Path(tmp) / "providers.json"
            _write_temp_providers(p_path)
            providers_data = json.loads(p_path.read_text(encoding="utf-8"))

        annotated = annotate_radar_with_local_state(
            providers=merged,
            providers_data=providers_data,
            user_overrides={
                "google-gemini": {
                    "cardStatus": "card_required",
                    "note": "Changed policy",
                    "updatedAt": "2026-12-29T00:00:00Z",
                }
            },
            probe_results={},
        )
        raw_json = json.dumps(annotated, ensure_ascii=False)
        self.assertNotIn("sk-super-secret-google-key", raw_json)
        self.assertNotIn("sk-or-secret", raw_json)

        by_id = {p["id"]: p for p in annotated}
        google = by_id["google-gemini"]
        self.assertTrue(google["connected"])
        self.assertEqual(google["magpieProviderId"], "google")
        self.assertTrue(google["hasKey"])
        self.assertEqual(google["effectiveCardStatus"], "card_required")
        self.assertEqual(google["userOverride"]["note"], "Changed policy")

        flash = next(m for m in google["models"] if m["id"] == "gemini-2.5-flash")
        self.assertTrue(flash["tickedInMagpie"])
        self.assertEqual(flash["inGroups"], ["free-loop"])

        zhipu = by_id["z-ai-zhipu-ai"]
        self.assertFalse(zhipu["connected"])
        self.assertFalse(zhipu["hasKey"])
        self.assertEqual(zhipu["effectiveCardStatus"], "no_card")

    def test_annotate_links_capability_table_probes_scores_and_normalized_match(self) -> None:
        providers = [
            {
                "id": "kilo-code",
                "name": "Kilo Code",
                "baseUrl": "https://api.kilo.ai/api/gateway",
                "upstreamCardStatus": "no_card",
                "upstreamAccessLabel": "No card",
                "sources": ["awesome-freellm-apis"],
                "models": [
                    {"id": "nvidia/nemotron-3.5-super-vl:free", "name": "Nemotron 3.5 Super VL", "contextWindow": "1M", "modalities": ["text", "vision"]},
                    {"id": "stealth/glyph-cluster", "name": "Glyph Cluster", "contextWindow": "256K", "modalities": ["text"]},
                ],
            },
            {
                "id": "other-host",
                "name": "Other Host",
                "baseUrl": "https://other.example/v1",
                "upstreamCardStatus": "no_card",
                "upstreamAccessLabel": "No card",
                "sources": ["awesome-freellm-apis"],
                "models": [
                    {"id": "vendor/nemotron-3.5-super-vl:free", "name": "Nemotron 3.5 Super VL", "contextWindow": "1M", "modalities": ["text", "vision"]},
                ],
            },
        ]
        providers_data = {
            "providers": [
                {"id": "kilo", "name": "kilo", "chat": "https://api.kilo.ai/api/gateway", "key": "k", "models": ["nvidia/nemotron-3.5-super-vl:free", "stealth/glyph-cluster"]},
            ],
            "groups": [
                {"id": "free-loop", "members": ["kilo/nvidia/nemotron-3.5-super-vl:free"]},
            ],
        }
        cap_table = {
            "updatedAt": "2026-12-29T01:00:00Z",
            "models": [
                {
                    "id": "kilo/nvidia/nemotron-3.5-super-vl:free",
                    "upstreamId": "nvidia/nemotron-3.5-super-vl:free",
                    "score": 19.7263,
                    "probeStatus": {"alive": True, "statusCode": 200, "reason": "ok", "via": "magpie", "probedAt": "2026-12-29T01:00:00Z"},
                    "scoresByVersion": {
                        "artificial_analysis@intelligence_index": {"source": "artificial_analysis", "version": "intelligence_index", "rawScore": 25.5, "normalizedScore": 39.45, "matchedName": "Nemotron 3.5 Super VL"}
                    },
                },
                {
                    "id": "kilo/stealth/glyph-cluster",
                    "upstreamId": "stealth/glyph-cluster",
                    "score": None,
                    "probeStatus": {"alive": False, "statusCode": None, "reason": "skipped_unscored", "via": None, "probedAt": None},
                    "scoresByVersion": {},
                },
            ],
        }
        # Newer radar probe on nemotron overrides older capability-table probe
        radar_probes = {
            "kilo/nvidia/nemotron-3.5-super-vl:free": {
                "fullId": "kilo/nvidia/nemotron-3.5-super-vl:free",
                "alive": False,
                "reason": "http_429",
                "probedAt": "2026-12-29T02:00:00Z",
                "scored": False,
                "score": None,
                "matchedScores": [],
            }
        }
        annotated = annotate_radar_with_local_state(
            providers=providers,
            providers_data=providers_data,
            user_overrides={},
            probe_results=radar_probes,
            capability_table=cap_table,
        )
        by_id = {p["id"]: p for p in annotated}
        kilo_models = {m["id"]: m for m in by_id["kilo-code"]["models"]}
        nem = kilo_models["nvidia/nemotron-3.5-super-vl:free"]
        self.assertEqual(nem["probeResult"]["reason"], "http_429")
        self.assertTrue(nem["scored"])
        self.assertEqual(nem["score"], 19.7263)
        self.assertEqual(nem["scoreSource"], "capability_table")

        glyph = kilo_models["stealth/glyph-cluster"]
        self.assertEqual(glyph["probeResult"]["reason"], "skipped_unscored")
        self.assertFalse(glyph["scored"])
        self.assertIsNone(glyph["score"])

        other_nem = by_id["other-host"]["models"][0]
        self.assertIsNone(other_nem["probeResult"])
        self.assertTrue(other_nem["scored"])
        self.assertEqual(other_nem["score"], 19.7263)
        self.assertEqual(other_nem["scoreSource"], "normalized_match")


class RadarStorageTests(unittest.TestCase):
    def test_atomic_upsert_provider_creates_and_merges_preserving_groups(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p_path = root / "providers.json"
            bak_dir = root / "backups"
            _write_temp_providers(p_path)

            # 1. Add new provider
            bak1, created1 = atomic_upsert_provider(
                providers_path=p_path,
                backup_dir=bak_dir,
                provider_id="groq",
                name="Groq",
                chat_url="https://api.groq.com/openai/v1/",
                api_key="gsk-test-new-key",
                models_to_add=("llama-3.3-70b-versatile",),
                website="https://groq.com",
                keys_url="https://console.groq.com/keys",
            )
            self.assertTrue(created1)
            self.assertTrue(bak1.exists())

            data1 = json.loads(p_path.read_text(encoding="utf-8"))
            self.assertEqual(data1["groups"][0]["name"], "免费切换")
            self.assertEqual(data1["groups"][0]["routing"], "drain")
            groq = next(p for p in data1["providers"] if p["id"] == "groq")
            self.assertEqual(groq["chat"], "https://api.groq.com/openai/v1")
            self.assertEqual(groq["models"], ["llama-3.3-70b-versatile"])

            # 2. Merge existing provider without overwriting key when api_key is None
            bak2, created2 = atomic_upsert_provider(
                providers_path=p_path,
                backup_dir=bak_dir,
                provider_id="groq",
                name="Groq",
                chat_url="https://api.groq.com/openai/v1",
                api_key=None,
                models_to_add=("llama-3.3-70b-versatile", "qwen/qwen3-32b"),
            )
            self.assertFalse(created2)
            self.assertTrue(bak2.exists())
            data2 = json.loads(p_path.read_text(encoding="utf-8"))
            groq2 = next(p for p in data2["providers"] if p["id"] == "groq")
            self.assertEqual(groq2["key"], "gsk-test-new-key")
            self.assertEqual(groq2["models"], ["llama-3.3-70b-versatile", "qwen/qwen3-32b"])

    def test_atomic_remove_provider_prunes_managed_groups_and_preserves_others(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p_path = root / "providers.json"
            bak_dir = root / "backups"
            _write_temp_providers(p_path)

            bak, removed_cnt = atomic_remove_provider(
                providers_path=p_path,
                backup_dir=bak_dir,
                provider_id="google",
                group_ids=("free-loop", "free-text-loop"),
            )
            self.assertTrue(bak.exists())
            self.assertEqual(removed_cnt, 1)

            data = json.loads(p_path.read_text(encoding="utf-8"))
            self.assertEqual([p["id"] for p in data["providers"]], ["openrouter"])
            self.assertEqual(data["groups"][0]["name"], "免费切换")
            self.assertEqual(data["groups"][0]["routing"], "drain")
            self.assertEqual(data["groups"][0]["members"], [])
            self.assertEqual(data["groups"][1]["members"], ["openrouter/meta/muse-ember-1.1:free"])


class RadarHttpIntegrationTests(unittest.TestCase):
    def test_radar_http_endpoints_card_override_connect_and_probe(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            p_path = root / "providers.json"
            _write_temp_providers(p_path)
            cfg = AppConfig(
                magpie=MagpieConfig(providers_path=str(p_path)),
                storage=StorageConfig(
                    capability_table_path=str(root / "cap.json"),
                    backup_dir=str(root / "backups"),
                    manual_order_db_path=str(root / "manual.db"),
                    manual_scores_path=str(root / "manual-scores.json"),
                ),
                web=WebConfig(host="127.0.0.1", port=0),
                radar=RadarConfig(state_path=str(root / "radar-state.json")),
            )
            coord = ControlPlaneCoordinator(
                cfg,
                config_path=root / "model-pick.toml",
                verify_fn=lambda base, gid: (True, "ok"),
            )
            merged = merge_radar_sources(
                [parse_free_llm_provider(_SAMPLE_FREE_LLM_GOOGLE), parse_free_llm_provider(_SAMPLE_FREE_LLM_ZHIPU)],
                parse_awesome_readme(_SAMPLE_AWESOME_MD),
            )
            coord.get_radar_snapshot(refresh=True, catalog_fetcher=lambda c, t: (merged, []))

            server = create_web_server(coord, host="127.0.0.1", port=0)
            port = int(server.server_address[1])
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base_url = f"http://127.0.0.1:{port}"
            try:
                # 1. GET /api/radar
                with urllib.request.urlopen(f"{base_url}/api/radar", timeout=5) as resp:
                    r1 = json.loads(resp.read().decode("utf-8"))
                    etag = r1["providersEtag"]
                self.assertEqual(r1["summary"]["total"], 3)
                self.assertEqual(r1["summary"]["connected"], 1)

                # 2. CSRF block on PUT /api/radar/card-status
                req_bad = urllib.request.Request(
                    f"{base_url}/api/radar/card-status",
                    data=b"{}",
                    method="PUT",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req_bad, timeout=5)
                self.assertEqual(ctx.exception.code, 403)
                ctx.exception.close()

                # 3. PUT /api/radar/card-status set & clear
                req_cs = urllib.request.Request(
                    f"{base_url}/api/radar/card-status",
                    data=json.dumps({"providerId": "z-ai-zhipu-ai", "cardStatus": "card_required", "note": "tested"}).encode("utf-8"),
                    headers={"Origin": base_url, "Content-Type": "application/json"},
                    method="PUT",
                )
                with urllib.request.urlopen(req_cs, timeout=5) as resp:
                    r2 = json.loads(resp.read().decode("utf-8"))
                z = next(p for p in r2["providers"] if p["id"] == "z-ai-zhipu-ai")
                self.assertEqual(z["effectiveCardStatus"], "card_required")

                req_clr = urllib.request.Request(
                    f"{base_url}/api/radar/card-status",
                    data=json.dumps({"providerId": "z-ai-zhipu-ai", "cardStatus": "follow_upstream"}).encode("utf-8"),
                    headers={"Origin": base_url, "Content-Type": "application/json"},
                    method="PUT",
                )
                with urllib.request.urlopen(req_clr, timeout=5) as resp:
                    r3 = json.loads(resp.read().decode("utf-8"))
                z2 = next(p for p in r3["providers"] if p["id"] == "z-ai-zhipu-ai")
                self.assertEqual(z2["effectiveCardStatus"], "no_card")

                # 4. POST /api/radar/connect stale If-Match -> 412
                secret_key = "sk-NEVER-ECHO-THIS-KEY-12345"
                req_stale = urllib.request.Request(
                    f"{base_url}/api/radar/connect",
                    data=json.dumps({
                        "providerId": "bigmodel",
                        "name": "BigModel",
                        "chatUrl": "https://open.bigmodel.cn/api/paas/v4",
                        "apiKey": secret_key,
                    }).encode("utf-8"),
                    headers={"Origin": base_url, "Content-Type": "application/json", "If-Match": '"stale"'},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx412:
                    urllib.request.urlopen(req_stale, timeout=5)
                self.assertEqual(ctx412.exception.code, 412)
                ctx412.exception.close()

                # 5. Valid POST /api/radar/connect -> 200, secret NOT in response
                req_ok = urllib.request.Request(
                    f"{base_url}/api/radar/connect",
                    data=json.dumps({
                        "providerId": "bigmodel",
                        "name": "BigModel",
                        "chatUrl": "https://open.bigmodel.cn/api/paas/v4",
                        "apiKey": secret_key,
                        "models": "glm-4.5-flash",
                    }).encode("utf-8"),
                    headers={"Origin": base_url, "Content-Type": "application/json", "If-Match": etag},
                    method="POST",
                )
                with urllib.request.urlopen(req_ok, timeout=5) as resp:
                    body_text = resp.read().decode("utf-8")
                    r4 = json.loads(body_text)
                self.assertNotIn(secret_key, body_text)
                self.assertTrue(r4["connectResult"]["created"])
                self.assertEqual(r4["summary"]["connected"], 2)
                self.assertNotEqual(r4["providersEtag"], compute_file_etag(root / "missing"))

                # 6. Probe single model & provider via coordinator directly with mocks
                fake_snap = LeaderboardSnapshot(
                    source_id="artificial_analysis",
                    version="intelligence_index",
                    fetched_at="2026-12-29T00:00:00Z",
                    entries=(LeaderboardEntry("Gemini 2.5 Flash", "gemini-2-5-flash", 50.0, 1),),
                )
                probe_res = coord.probe_radar_target(
                    {"providerId": "google-gemini", "modelId": "gemini-2.5-flash"},
                    probe_fn=lambda models, **kw: {
                        m.full_id: ProbeResult(m.full_id, True, 200, "ok", "2026-12-29T00:00:00Z", "magpie")
                        for m in models
                    },
                    lb_fetcher=lambda c, now: [fake_snap],
                )
                self.assertEqual(len(probe_res["probeResults"]), 1)
                pr0 = probe_res["probeResults"][0]
                self.assertTrue(pr0["alive"])
                self.assertTrue(pr0["scored"])
                self.assertEqual(pr0["score"], 100.0)

                # 7. Unconnected provider direct probe with transient key (does NOT touch providers.json or leak key)
                transient_secret = "sk-transient-probe-only-99999"
                before_bytes = p_path.read_bytes()
                with (
                    patch(
                        "model_pick.runtime.probe_upstream_direct",
                        return_value={
                            "acme-paid-card/acme-1": ProbeResult(
                                "acme-paid-card/acme-1", True, 200, "ok", "2026-12-29T01:00:00Z", "direct"
                            )
                        },
                    ) as mock_direct,
                    patch.object(
                        coord,
                        "_get_cached_leaderboards",
                        return_value=([fake_snap], []),
                    ),
                ):
                    req_probe = urllib.request.Request(
                        f"{base_url}/api/radar/probe",
                        data=json.dumps(
                            {
                                "providerId": "acme-paid-card",
                                "modelId": "acme-1",
                                "apiKey": transient_secret,
                            }
                        ).encode("utf-8"),
                        headers={"Origin": base_url, "Content-Type": "application/json"},
                        method="POST",
                    )
                    with urllib.request.urlopen(req_probe, timeout=5) as resp:
                        probe_body = resp.read().decode("utf-8")
                        pr_resp = json.loads(probe_body)

                # Transient key used for direct probe, never written to providers.json or radar-state.json or response
                mock_direct.assert_called_once()
                self.assertEqual(mock_direct.call_args.kwargs["api_key"], transient_secret)
                self.assertEqual(p_path.read_bytes(), before_bytes)
                self.assertNotIn(transient_secret, probe_body)
                self.assertNotIn(transient_secret, (root / "radar-state.json").read_text(encoding="utf-8"))
                self.assertTrue(pr_resp["probeResults"][0]["alive"])
                self.assertEqual(pr_resp["probeResults"][0]["via"], "direct")

                # 8. probe_upstream_direct redacts secret on transport exception
                from model_pick.config import ProbeConfig
                from model_pick.domain.radar import radar_model_to_catalog_model

                cat_m = radar_model_to_catalog_model("bigmodel", {"id": "glm-4.5-flash", "modalities": ["text"]})
                direct_res = probe_upstream_direct(
                    [cat_m],
                    chat_base_url="https://open.bigmodel.cn/api/paas/v4",
                    api_key=transient_secret,
                    probe_cfg=ProbeConfig(),
                    probed_at="2026-12-29T01:00:00Z",
                    post_fn=lambda *a, **kw: (_ for _ in ()).throw(RuntimeError(f"bad auth {transient_secret}")),
                )
                self.assertFalse(direct_res[cat_m.full_id].alive)
                self.assertNotIn(transient_secret, direct_res[cat_m.full_id].reason)

                # 9. DELETE /api/radar/provider (stale If-Match -> 412, valid -> 200 & prunes group)
                req_del_stale = urllib.request.Request(
                    f"{base_url}/api/radar/provider?providerId=google",
                    headers={"Origin": base_url, "If-Match": '"stale"'},
                    method="DELETE",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx_del412:
                    urllib.request.urlopen(req_del_stale, timeout=5)
                self.assertEqual(ctx_del412.exception.code, 412)
                ctx_del412.exception.close()

                cur_etag = compute_file_etag(p_path)
                req_del_ok = urllib.request.Request(
                    f"{base_url}/api/radar/provider?providerId=google",
                    headers={"Origin": base_url, "If-Match": cur_etag},
                    method="DELETE",
                )
                with urllib.request.urlopen(req_del_ok, timeout=5) as resp:
                    del_resp = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(del_resp["removeResult"]["providerId"], "google")
                self.assertEqual(del_resp["removeResult"]["removedGroupMembers"], 1)
                self.assertEqual(del_resp["summary"]["connected"], 1)
                after_data = json.loads(p_path.read_text(encoding="utf-8"))
                self.assertFalse(any(p["id"] == "google" for p in after_data["providers"]))
                self.assertEqual(after_data["groups"][0]["members"], [])
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
