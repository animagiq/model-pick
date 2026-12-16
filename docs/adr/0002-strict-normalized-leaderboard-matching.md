# Strict Normalized Leaderboard Matching

Model names from OpenRouter and opencode-zen catalogs are matched against Terminal-Bench and LMArena WebDev leaderboard entries exclusively by exact equality after deterministic normalization (case folding, provider-prefix/free-tag stripping, and separator unification), with no fuzzy string matching or similarity guessing. Free-tier model catalogs frequently contain similarly named variants (`flash`, `lite`, `mini`, `preview`, `-vl`) with vastly different capabilities, so misattributing a flagship score to a lightweight variant would silently corrupt group ordering.

## Consequences

- Models whose normalized identifier does not exactly match a leaderboard entry are recorded as unscored in the capability table and ranked after scored models using capability tiebreakers (`contextWindow`, `reasoning`, `tools`).
- Improving leaderboard coverage relies on explicit, deterministic normalization rules or upstream `canonical_id` fields rather than heuristic thresholds.
