# Offline Member Reconciliation Boundary

`model-pick` only maintains the `members` list and ordering of magpie's `free-loop` group offline and must never implement request-time drain, retry, cooldown state machines, load balancing, or per-request model selection, nor touch any Pi-side configuration. Magpie already handles `routing: "drain"` and runtime resilience natively, while Pi is contractually pinned to `group/free-loop`; duplicating runtime routing state in an external cron script would create split-brain behavior and hard-to-debug overrides.

## Consequences

- Failed liveness probes exclude a model only for the current cycle and re-probe it from scratch on the next cycle without persistent ban/cooldown state.
- Any runtime routing issue inside `group/free-loop` must be fixed in magpie's group configuration or member ordering rather than by adding a proxy layer in `model-pick`.
