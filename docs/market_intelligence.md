# Market Intelligence

The market_intelligence service compares source-attributed opening/current market values and handle/ticket shares.

- Only fresh, verified, timestamped observations are scored.
- Missing, stale, inferred, conflicted, and future-dated observations are surfaced as unknown.
- Duplicate market fields and invalid percentages fail closed.
- Line movement and handle/ticket divergence are descriptive context, not proof of predictive advantage.
- Output is explicitly uncalibrated and cannot independently change projections, lineups, or waiver rankings.
- Historical snapshots and verified outcomes are required before calibration or decision impact.

Supported fields per market family: opening, current, tickets, handle.
