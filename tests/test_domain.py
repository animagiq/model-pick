"""Unit tests for pure domain logic (filtering, normalization, scoring, hysteresis, capability table)."""

from __future__ import annotations

import unittest

from model_pick.config import (
    ArtificialAnalysisSourceConfig,
    FilterConfig,
    GroupConfig,
    LMArenaWebDevSourceConfig,
    ScoringConfig,
    TerminalBenchSourceConfig,
)
from model_pick.domain.capability import (
    apply_manual_scores_to_capability_table,
    build_capability_table,
    parse_hysteresis_state,
)
from model_pick.domain.filter import (
    filter_candidates,
    filter_config_for_group,
    parse_opencode_zen_models,
    parse_openrouter_models,
)
from model_pick.domain.models import (
    CatalogModel,
    HysteresisState,
    LeaderboardEntry,
    LeaderboardSnapshot,
    ManualOrderState,
    ProbeResult,
)
from model_pick.domain.normalize import candidate_match_keys, normalize_model_name
from model_pick.domain.reconcile import reconcile_members
from model_pick.domain.scoring import score_and_rank


class FilterTests(unittest.TestCase):
    def test_openrouter_and_opencode_zen_filtering(self) -> None:
        or_payload = {
            "data": [
                {
                    "id": "meta/muse-ember-1.1:free",
                    "name": "Meta: Muse Ember 1.1 (free)",
                    "context_length": 1048576,
                    "architecture": {
                        "input_modalities": ["text", "image"],
                        "output_modalities": ["text"],
                    },
                    "pricing": {"prompt": "0", "completion": "0"},
                    "supported_parameters": ["tools", "reasoning"],
                },
                {
                    "id": "vendor/foo-image:free",
                    "name": "Foo Image",
                    "context_length": 128000,
                    "architecture": {
                        "input_modalities": ["text", "image"],
                        "output_modalities": ["text"],
                    },
                    "pricing": {"prompt": "0", "completion": "0"},
                    "supported_parameters": ["tools"],
                },
                {
                    "id": "google/lyria-3-pro-preview",
                    "name": "Lyria Audio",
                    "context_length": 100000,
                    "architecture": {
                        "input_modalities": ["text", "image"],
                        "output_modalities": ["text", "audio"],
                    },
                    "pricing": {"prompt": "0", "completion": "0"},
                    "supported_parameters": ["tools"],
                },
                {
                    "id": "openrouter/free",
                    "name": "Free Models Router",
                    "context_length": 200000,
                    "architecture": {
                        "input_modalities": ["text", "image"],
                        "output_modalities": ["text"],
                    },
                    "pricing": {"prompt": "0", "completion": "0"},
                    "supported_parameters": ["tools"],
                },
            ]
        }
        zen_payload = {
            "data": [
                {
                    "id": "deepseek-v4.1-flash-free",
                    "name": "DeepSeek V4.1 Flash Free",
                    "canonical_id": "deepseek/deepseek-v4.1-flash-1017",
                    "type": "chat",
                    "modalities": {"input": ["text", "image/png"], "output": ["text"]},
                    "capabilities": {
                        "tools": {"supported": True},
                        "reasoning": {"supported": True},
                    },
                    "limit": {"context": 200000},
                    "cost": {"text": {"input": {"price": 0}, "output": {"price": 0}}},
                },
                {
                    "id": "jev-1.13-free",
                    "name": "Jev 1.13 Free",
                    "type": "decision",
                    "modalities": {"input": ["text", "image/png"], "output": ["decision"]},
                    "capabilities": {"tools": {"supported": True}, "reasoning": {"supported": False}},
                    "limit": {"context": 64000},
                    "cost": {"text": {"input": {"price": 0}, "output": {"price": 0}}},
                },
                {
                    "id": "paid-chat",
                    "name": "Paid Chat",
                    "type": "chat",
                    "modalities": {"input": ["text", "image/jpeg"], "output": ["text"]},
                    "capabilities": {"tools": {"supported": True}, "reasoning": {"supported": True}},
                    "limit": {"context": 200000},
                    "cost": {"text": {"input": {"price": 0.5}, "output": {"price": 1.0}}},
                },
            ]
        }

        models = parse_openrouter_models(or_payload) + parse_opencode_zen_models(zen_payload)
        eligible, rejected = filter_candidates(models, FilterConfig())
        self.assertEqual(
            [m.full_id for m in eligible],
            ["openrouter/meta/muse-ember-1.1:free", "opencode-zen/deepseek-v4.1-flash-free"],
        )
        self.assertEqual(rejected["openrouter/vendor/foo-image:free"], "excluded_substring:-image")
        self.assertEqual(rejected["openrouter/google/lyria-3-pro-preview"], "output_modality_mismatch")
        self.assertEqual(rejected["openrouter/openrouter/free"], "excluded_id")
        self.assertEqual(rejected["opencode-zen/jev-1.13-free"], "excluded_type:decision")
        self.assertEqual(rejected["opencode-zen/paid-chat"], "non_zero_pricing")

    def test_pure_text_group_filter_allows_text_only_with_tools(self) -> None:
        or_payload = {
            "data": [
                {
                    "id": "z-ai/glm-5.3:free",
                    "name": "GLM 5.3 (free)",
                    "context_length": 1048576,
                    "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
                    "pricing": {"prompt": "0", "completion": "0"},
                    "supported_parameters": ["tools", "reasoning"],
                },
                {
                    "id": "meta/muse-ember-1.1:free",
                    "name": "Muse Ember 1.1 (free)",
                    "context_length": 1048576,
                    "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
                    "pricing": {"prompt": "0", "completion": "0"},
                    "supported_parameters": ["tools", "reasoning"],
                },
            ]
        }
        models = parse_openrouter_models(or_payload)
        mm_eligible, _ = filter_candidates(
            models,
            filter_config_for_group(
                FilterConfig(), GroupConfig(id="free-loop", label="mm", required_input_modality="image")
            ),
        )
        txt_eligible, txt_rejected = filter_candidates(
            models,
            filter_config_for_group(
                FilterConfig(),
                GroupConfig(
                    id="free-text-loop",
                    label="txt",
                    required_input_modality=None,
                    exclude_input_modalities=("image",),
                ),
            ),
        )
        self.assertEqual([m.full_id for m in mm_eligible], ["openrouter/meta/muse-ember-1.1:free"])
        self.assertEqual([m.full_id for m in txt_eligible], ["openrouter/z-ai/glm-5.3:free"])
        self.assertEqual(
            txt_rejected["openrouter/meta/muse-ember-1.1:free"],
            "excluded_input_modality:image",
        )


class NormalizeAndScoringTests(unittest.TestCase):
    def test_strict_normalization_prevents_fuzzy_collisions(self) -> None:
        self.assertEqual(normalize_model_name("meta/muse-ember-1.1:free"), "muse-ember-1-1")
        self.assertEqual(normalize_model_name("Meta: Muse Ember 1.1 (free)"), "muse-ember-1-1")
        self.assertEqual(normalize_model_name("DeepSeek V4.1 Flash Free"), "deepseek-v4-1-flash")
        self.assertEqual(normalize_model_name("deepseek-v4.1-flash-free"), "deepseek-v4-1-flash")
        self.assertNotEqual(
            normalize_model_name("Nemotron 3.5 Super VL"),
            normalize_model_name("Nemotron 3.5 Lightning"),
        )
        self.assertNotEqual(
            normalize_model_name("GPT-6.3 Astra (Max)"),
            normalize_model_name("GPT-6.3 Astra"),
        )

    def test_scoring_orders_scored_before_unscored_and_uses_tiebreakers(self) -> None:
        m_scored = CatalogModel(
            full_id="opencode-zen/deepseek-v4.1-flash-free",
            provider_id="opencode-zen",
            upstream_id="deepseek-v4.1-flash-free",
            canonical_id="deepseek/deepseek-v4.1-flash-1017",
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
        m_unscored_big = CatalogModel(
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
        m_unscored_small_no_reason = CatalogModel(
            full_id="openrouter/acme/small:free",
            provider_id="openrouter",
            upstream_id="acme/small:free",
            canonical_id=None,
            display_name="Acme Small (free)",
            model_type="chat",
            context_window=256000,
            input_modalities=("text", "image"),
            output_modalities=("text",),
            supports_tools=True,
            supports_reasoning=False,
            supports_vision=True,
            prompt_price=0.0,
            completion_price=0.0,
        )

        tb = LeaderboardSnapshot(
            source_id="terminal_bench",
            version="4.1",
            fetched_at="2026-12-14T00:00:00Z",
            entries=(
                LeaderboardEntry("Top Model", normalize_model_name("Top Model"), 80.0, 1),
                LeaderboardEntry(
                    "DeepSeek V4.1 Flash",
                    normalize_model_name("DeepSeek V4.1 Flash"),
                    40.0,
                    2,
                ),
            ),
        )
        lm = LeaderboardSnapshot(
            source_id="lmarena_webdev",
            version="2026-12-13",
            fetched_at="2026-12-14T00:00:00Z",
            entries=(
                LeaderboardEntry("Top Web", normalize_model_name("Top Web"), 2000.0, 1),
                LeaderboardEntry(
                    "deepseek-v4.1-flash",
                    normalize_model_name("deepseek-v4.1-flash"),
                    1000.0,
                    2,
                ),
            ),
        )
        cfg = ScoringConfig(
            terminal_bench=TerminalBenchSourceConfig(enabled=True, weight=0.5),
            lmarena_webdev=LMArenaWebDevSourceConfig(enabled=True, weight=0.5),
            artificial_analysis=ArtificialAnalysisSourceConfig(enabled=False, weight=0.0),
        )
        ranked = score_and_rank(
            [m_unscored_small_no_reason, m_unscored_big, m_scored],
            [tb, lm],
            cfg,
        )
        self.assertEqual(
            [x.model.full_id for x in ranked],
            [
                "opencode-zen/deepseek-v4.1-flash-free",
                "openrouter/meta/muse-ember-1.1:free",
                "openrouter/acme/small:free",
            ],
        )
        self.assertTrue(ranked[0].scored)
        self.assertEqual(ranked[0].composite_score, 50.0)
        self.assertFalse(ranked[1].scored)
        self.assertIsNone(ranked[1].composite_score)

    def test_capability_table_appends_new_leaderboard_version_column(self) -> None:
        m = CatalogModel(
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
        snap_v41 = LeaderboardSnapshot(
            source_id="terminal_bench",
            version="4.1",
            fetched_at="2026-12-14T00:00:00Z",
            entries=(LeaderboardEntry("DeepSeek V4.1 Flash", "deepseek-v4-1-flash", 55.0, 1),),
        )
        ranked1 = score_and_rank([m], [snap_v41], ScoringConfig())
        probes = {
            m.full_id: ProbeResult(m.full_id, True, 200, "ok", "2026-12-14T00:00:00Z")
        }
        table1 = build_capability_table(
            ranked1, probes, [snap_v41], HysteresisState(current_head=m.full_id), "2026-12-14T00:00:00Z"
        )

        snap_v42 = LeaderboardSnapshot(
            source_id="terminal_bench",
            version="4.2",
            fetched_at="2026-12-20T00:00:00Z",
            entries=(LeaderboardEntry("DeepSeek V4.1 Flash", "deepseek-v4-1-flash", 60.0, 1),),
        )
        ranked2 = score_and_rank([m], [snap_v42], ScoringConfig())
        table2 = build_capability_table(
            ranked2,
            probes,
            [snap_v42],
            parse_hysteresis_state(table1),
            "2026-12-20T00:00:00Z",
            previous_table=table1,
        )
        cols = table2["leaderboard_columns"]
        self.assertIn("terminal_bench@4.1", cols)
        self.assertIn("terminal_bench@4.2", cols)
        scores_by_ver = table2["models"][0]["scoresByVersion"]
        self.assertIn("terminal_bench@4.1", scores_by_ver)
        self.assertIn("terminal_bench@4.2", scores_by_ver)

        # Legacy date-suffixed AA columns & superseded lmarena date columns are pruned automatically
        legacy_prev = {
            "leaderboard_columns": {
                "artificial_analysis@intelligence_index@2026-12-14": {"source": "artificial_analysis"},
                "artificial_analysis@intelligence_index@2026-12-15": {"source": "artificial_analysis"},
                "lmarena_webdev@2026-12-13": {"source": "lmarena_webdev"},
            },
            "models": [
                {
                    "id": m.full_id,
                    "scoresByVersion": {
                        "artificial_analysis@intelligence_index@2026-12-14": {"rawScore": 30.0},
                        "lmarena_webdev@2026-12-13": {"rawScore": 1500.0},
                    },
                }
            ],
        }
        aa_now = LeaderboardSnapshot("artificial_analysis", "intelligence_index", "2026-12-16T00:00:00Z", (LeaderboardEntry("DeepSeek V4.1 Flash", "deepseek-v4-1-flash", 33.0, 1),))
        lm_now = LeaderboardSnapshot("lmarena_webdev", "2026-12-20", "2026-12-16T00:00:00Z", (LeaderboardEntry("DeepSeek V4.1 Flash", "deepseek-v4-1-flash", 1600.0, 1),))
        ranked3 = score_and_rank([m], [aa_now, lm_now], ScoringConfig())
        table3 = build_capability_table(
            ranked3,
            probes,
            [aa_now, lm_now],
            parse_hysteresis_state(table2),
            "2026-12-16T00:00:00Z",
            previous_table=legacy_prev,
        )
        self.assertEqual(
            sorted(table3["leaderboard_columns"].keys()),
            ["artificial_analysis@intelligence_index", "lmarena_webdev@2026-12-20"],
        )
        self.assertEqual(
            sorted(table3["models"][0]["scoresByVersion"].keys()),
            ["artificial_analysis@intelligence_index", "lmarena_webdev@2026-12-20"],
        )

    def test_capability_table_places_invalid_models_after_alive_on_score_tie(self) -> None:
        """同分时探活无效模型应排在存活模型之后，且无榜单分同分时同理。"""
        def _mk_model(full_id: str, display_name: str) -> CatalogModel:
            provider, upstream = full_id.split("/", 1)
            return CatalogModel(
                full_id=full_id,
                provider_id=provider,
                upstream_id=upstream,
                canonical_id=None,
                display_name=display_name,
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

        m_dead_tie = _mk_model("kilo/meta/muse-ember-1.1", "Muse Ember 1.1")
        m_alive_tie_1 = _mk_model("kilo/meta/muse-ember-1.1:free", "Muse Ember 1.1 (free)")
        m_alive_tie_2 = _mk_model("openrouter/meta/muse-ember-1.1:free", "Muse Ember 1.1 (free)")
        m_alive_lower = _mk_model("opencode-zen/deepseek-v4.1-flash-free", "DeepSeek V4.1 Flash Free")
        m_unscored_dead = _mk_model("kilo/aaa/unscored-dead", "Unscored Dead")
        m_unscored_alive = _mk_model("kilo/zzz/unscored-alive", "Unscored Alive")

        snap = LeaderboardSnapshot(
            source_id="terminal_bench",
            version="4.1",
            fetched_at="2026-12-15T00:00:00Z",
            entries=(
                LeaderboardEntry("Muse Ember 1.1", "muse-ember-1-1", 47.27, 1),
                LeaderboardEntry("DeepSeek V4.1 Flash", "deepseek-v4-1-flash", 38.48, 2),
            ),
        )
        ranked = score_and_rank(
            [
                m_dead_tie,
                m_alive_tie_1,
                m_alive_tie_2,
                m_alive_lower,
                m_unscored_dead,
                m_unscored_alive,
            ],
            [snap],
            ScoringConfig(),
        )
        probes = {
            m_dead_tie.full_id: ProbeResult(
                m_dead_tie.full_id, False, 402, "http_402:Add credits", "2026-12-15T00:00:00Z"
            ),
            m_alive_tie_1.full_id: ProbeResult(
                m_alive_tie_1.full_id, True, 200, "ok", "2026-12-15T00:00:00Z"
            ),
            m_alive_tie_2.full_id: ProbeResult(
                m_alive_tie_2.full_id, True, 200, "ok", "2026-12-15T00:00:00Z"
            ),
            m_alive_lower.full_id: ProbeResult(
                m_alive_lower.full_id, True, 200, "ok", "2026-12-15T00:00:00Z"
            ),
            m_unscored_dead.full_id: ProbeResult(
                m_unscored_dead.full_id, False, 402, "http_402:Add credits", "2026-12-15T00:00:00Z"
            ),
            m_unscored_alive.full_id: ProbeResult(
                m_unscored_alive.full_id, True, 200, "ok", "2026-12-15T00:00:00Z"
            ),
        }
        table = build_capability_table(
            ranked,
            probes,
            [snap],
            HysteresisState(current_head=m_alive_tie_1.full_id),
            "2026-12-15T00:00:00Z",
        )
        rows = table["models"]
        self.assertEqual(
            [r["id"] for r in rows],
            [
                "kilo/meta/muse-ember-1.1:free",
                "openrouter/meta/muse-ember-1.1:free",
                "kilo/meta/muse-ember-1.1",
                "opencode-zen/deepseek-v4.1-flash-free",
                "kilo/zzz/unscored-alive",
                "kilo/aaa/unscored-dead",
            ],
        )
        self.assertEqual([r["rank"] for r in rows], [1, 2, None, 3, 4, None])
        self.assertFalse(rows[2]["probeStatus"]["alive"])


class ReconcileTests(unittest.TestCase):
    def test_head_hysteresis_requires_two_consecutive_cycles(self) -> None:
        # Current head is A, challenger B ranks #1 on cycle 1 -> hold A at head.
        plan1 = reconcile_members(
            ranked_alive_ids=["B", "A", "C"],
            current_members=["A", "B", "C"],
            prev_hysteresis=HysteresisState(current_head="A"),
            hysteresis_cycles=2,
            sync_provider_models=False,
        )
        self.assertEqual(plan1.desired_members, ("A", "B", "C"))
        self.assertFalse(plan1.head_changed)
        self.assertFalse(plan1.changed)
        self.assertEqual(plan1.next_hysteresis.pending_head, "B")
        self.assertEqual(plan1.next_hysteresis.consecutive_cycles, 1)

        # Cycle 2: B still #1 -> switch head to B!
        plan2 = reconcile_members(
            ranked_alive_ids=["B", "A", "C"],
            current_members=list(plan1.desired_members),
            prev_hysteresis=plan1.next_hysteresis,
            hysteresis_cycles=2,
            sync_provider_models=False,
        )
        self.assertEqual(plan2.desired_members, ("B", "A", "C"))
        self.assertTrue(plan2.head_changed)
        self.assertTrue(plan2.changed)
        self.assertEqual(plan2.next_hysteresis.current_head, "B")
        self.assertIsNone(plan2.next_hysteresis.pending_head)
        self.assertEqual(plan2.next_hysteresis.consecutive_cycles, 0)

    def test_dead_current_head_promotes_challenger_immediately(self) -> None:
        plan = reconcile_members(
            ranked_alive_ids=["B", "C"],
            current_members=["A", "B", "C"],
            prev_hysteresis=HysteresisState(current_head="A"),
            hysteresis_cycles=2,
            sync_provider_models=False,
        )
        self.assertEqual(plan.desired_members, ("B", "C"))
        self.assertTrue(plan.head_changed)
        self.assertTrue(plan.changed)

    def test_provider_ticks_detected_when_enabled(self) -> None:
        providers_data = {
            "providers": [
                {"id": "openrouter", "models": ["meta/muse-ember-1.1:free"]},
                {"id": "opencode-zen", "models": ["deepseek-v4.1-flash-free"]},
            ],
            "groups": [{"id": "free-loop", "members": ["opencode-zen/deepseek-v4.1-flash-free"]}],
        }
        plan = reconcile_members(
            ranked_alive_ids=[
                "opencode-zen/deepseek-v4.1-flash-free",
                "openrouter/nvidia/nemotron-3.5-super-vl:free",
            ],
            current_members=["opencode-zen/deepseek-v4.1-flash-free"],
            prev_hysteresis=HysteresisState(current_head="opencode-zen/deepseek-v4.1-flash-free"),
            hysteresis_cycles=2,
            providers_data=providers_data,
            sync_provider_models=True,
        )
        self.assertEqual(
            plan.provider_ticks_to_add,
            {"openrouter": ("nvidia/nemotron-3.5-super-vl:free",)},
        )
        self.assertTrue(plan.changed)

    def test_manual_order_preserves_alive_and_prunes_unavailable(self) -> None:
        # B is locked ahead of A and C; ranked_alive_ids has A dead and D newly discovered
        manual = ManualOrderState(locked=True, ordered_members=("B", "A", "C"), updated_at="2026-12-14T00:00:00Z")
        plan = reconcile_members(
            ranked_alive_ids=["C", "D", "B"],
            current_members=["B", "A", "C"],
            prev_hysteresis=HysteresisState(current_head="B"),
            hysteresis_cycles=2,
            sync_provider_models=False,
            manual_order=manual,
        )
        # Dead 'A' pruned, surviving manual order ('B', 'C') kept first, new 'D' appended
        self.assertEqual(plan.desired_members, ("B", "C", "D"))
        self.assertIsNotNone(plan.next_manual_order)
        self.assertTrue(plan.next_manual_order.locked)
        self.assertEqual(plan.next_manual_order.ordered_members, ("B", "C"))

        # If all manually ordered members die, unlock and fall back to ranked_alive_ids
        plan_all_dead = reconcile_members(
            ranked_alive_ids=["D"],
            current_members=["B", "C"],
            prev_hysteresis=HysteresisState(current_head="B"),
            hysteresis_cycles=2,
            sync_provider_models=False,
            manual_order=manual,
        )
        self.assertEqual(plan_all_dead.desired_members, ("D",))
        self.assertFalse(plan_all_dead.next_manual_order.locked)

    def test_manual_score_override_recomputes_composite_and_ranks(self) -> None:
        m_ds = CatalogModel(
            full_id="opencode-zen/deepseek-v4.1-flash-free",
            provider_id="opencode-zen",
            upstream_id="deepseek-v4.1-flash-free",
            canonical_id="deepseek/deepseek-v4.1-flash-1214",
            display_name="DeepSeek V4.1 Flash 1214 Free",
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
        m_me = CatalogModel(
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
        tb_snap = LeaderboardSnapshot(
            source_id="terminal_bench",
            version="4.1",
            fetched_at="2026-12-16T00:00:00Z",
            entries=(LeaderboardEntry("Muse Ember 1.1", "muse-ember-1-1", 47.27, 1),),
        )
        cfg = ScoringConfig(
            terminal_bench=TerminalBenchSourceConfig(enabled=True, weight=1.0),
            lmarena_webdev=LMArenaWebDevSourceConfig(enabled=False, weight=0.0),
            artificial_analysis=ArtificialAnalysisSourceConfig(enabled=False, weight=0.0),
        )
        ranked_auto = score_and_rank([m_ds, m_me], [tb_snap], cfg)
        self.assertEqual([x.model.full_id for x in ranked_auto], [m_me.full_id, m_ds.full_id])

        # Manual override on DeepSeek TB 4.1 = 61.1 elevates it to #1
        overrides = {m_ds.full_id: {"terminal_bench": 61.1}}
        ranked_manual = score_and_rank([m_ds, m_me], [tb_snap], cfg, manual_scores=overrides)
        self.assertEqual([x.model.full_id for x in ranked_manual], [m_ds.full_id, m_me.full_id])

        probes = {
            m_ds.full_id: ProbeResult(m_ds.full_id, True, 200, "ok", "2026-12-16T00:00:00Z"),
            m_me.full_id: ProbeResult(m_me.full_id, True, 200, "ok", "2026-12-16T00:00:00Z"),
        }
        table = build_capability_table(
            ranked_auto, probes, [tb_snap], HysteresisState(current_head=m_me.full_id), "2026-12-16T00:00:00Z"
        )
        updated = apply_manual_scores_to_capability_table(
            table, overrides, cfg, "2026-12-16T01:00:00Z", primary_group_id="free-loop"
        )
        self.assertEqual(updated["models"][0]["id"], m_ds.full_id)
        self.assertEqual(updated["models"][0]["ranksByGroup"]["free-loop"], 1)
        self.assertEqual(
            updated["models"][0]["scoresByVersion"]["terminal_bench@4.1"]["matchedName"],
            "manual_override",
        )


if __name__ == "__main__":
    unittest.main()
