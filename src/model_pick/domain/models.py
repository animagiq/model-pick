"""Pure domain data models (no I/O)."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class CatalogModel:
    full_id: str
    provider_id: str
    upstream_id: str
    canonical_id: str | None
    display_name: str
    model_type: str
    context_window: int
    input_modalities: tuple[str, ...]
    output_modalities: tuple[str, ...]
    supports_tools: bool
    supports_reasoning: bool
    supports_vision: bool
    prompt_price: float | None
    completion_price: float | None


@dataclass(frozen=True)
class LeaderboardEntry:
    model_name: str
    normalized_name: str
    raw_score: float
    rank: int | None = None


@dataclass(frozen=True)
class LeaderboardSnapshot:
    source_id: str
    version: str
    fetched_at: str
    entries: tuple[LeaderboardEntry, ...]

    @property
    def column_key(self) -> str:
        return f"{self.source_id}@{self.version}"


@dataclass(frozen=True)
class MatchedSourceScore:
    source_id: str
    version: str
    column_key: str
    raw_score: float
    normalized_score: float
    matched_name: str
    fetched_at: str


@dataclass(frozen=True)
class ScoredCandidate:
    model: CatalogModel
    composite_score: float | None
    scored: bool
    matched_scores: tuple[MatchedSourceScore, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class ProbeResult:
    full_id: str
    alive: bool
    status_code: int | None
    reason: str
    probed_at: str
    via: str = "magpie"


@dataclass(frozen=True)
class HysteresisState:
    current_head: str | None = None
    pending_head: str | None = None
    consecutive_cycles: int = 0


@dataclass(frozen=True)
class ManualOrderState:
    locked: bool = False
    ordered_members: tuple[str, ...] = ()
    updated_at: str | None = None


@dataclass(frozen=True)
class ReconcilePlan:
    desired_members: tuple[str, ...]
    changed: bool
    head_changed: bool
    next_hysteresis: HysteresisState
    provider_ticks_to_add: dict[str, tuple[str, ...]] = field(default_factory=dict)
    next_manual_order: ManualOrderState | None = None
