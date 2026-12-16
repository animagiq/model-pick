# Free-Loop Group Maintenance

The bounded context responsible for discovering, filtering, scoring, probing, and reconciling the ordered member list of magpie's `free-loop` model group.

## Language

### Catalog & Filtering

**Upstream Catalog**:
The live model directory published by a **Source Provider** describing model pricing, modalities, context limits, and supported parameters.
_Avoid_: Model list, registry, feed

**Source Provider**:
An external model upstream integrated into magpie that supplies free models, specifically `openrouter` or `opencode-zen`.
_Avoid_: Vendor, backend, upstream channel

**Candidate Model**:
A model from an **Upstream Catalog** that satisfies all free, text-output, multimodal image-input, and tool-calling eligibility rules.
_Avoid_: Free model, eligible model, target model

**Qualified Member**:
A **Candidate Model** that passed the current cycle's **Liveness Probe** and is eligible to enter the **Target Group**.
_Avoid_: Active model, healthy model, live model

### Scoring & Capability Table

**Capability Table**:
The persisted ledger recording each **Candidate Model**'s metadata, **Liveness Probe** result, and versioned **Leaderboard Score** snapshots across cycles.
_Avoid_: Score cache, model database, state file

**Leaderboard Source**:
A public benchmark source without API-key requirements—specifically Artificial Analysis, Terminal-Bench, or LMArena WebDev—whose **Leaderboard Version** columns are tracked in the **Capability Table**.
_Avoid_: Ranking site, benchmark API, external metric

**Leaderboard Version**:
A published edition identifier of a **Leaderboard Source** that forms a distinct score column in the **Capability Table** when newly observed.
_Avoid_: Snapshot tag, release label

**Normalized Model Name**:
A canonical identifier derived deterministically by unifying case, separators, and whitespace so an **Upstream Catalog** entry can be matched strictly against a **Leaderboard Source** entry.
_Avoid_: Fuzzy name, alias, guessed mapping

**Leaderboard Score**:
A numeric rating attributed to a **Candidate Model** from a **Leaderboard Source** only when an exact **Normalized Model Name** match exists.
_Avoid_: Estimated score, rank weight

### Probing & Reconciliation

**Liveness Probe**:
A minimal gateway request sent during a maintenance cycle to verify that a **Candidate Model** is currently reachable and not delisted.
_Avoid_: Health check loop, cooldown check, load test

**Target Group**:
The fixed `free-loop` group in magpie exposed to Pi exclusively as `group/free-loop`, whose routing policy remains `drain`.
_Avoid_: Virtual model, Pi model, route group

**Group Head**:
The first-ranked **Qualified Member** in the **Target Group**'s ordered member list.
_Avoid_: Primary model, default model

**Head Hysteresis**:
The stability rule requiring a new top-ranked **Qualified Member** to hold first place for consecutive cycles before replacing the current **Group Head**.
_Avoid_: Debounce, cooldown, sticky routing

**Reconciliation**:
The idempotent cycle step that compares the desired ordered **Qualified Member** list against the **Target Group**'s current configuration and atomically applies changes only when they differ.
_Avoid_: Sync, reload, hot-swap
