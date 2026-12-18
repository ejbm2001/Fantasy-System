# Sportsbook Market & Money Flow Intelligence

## Scope

D.N.A. stores source-attributed, timestamped snapshots for opening, current and closing NFL game markets. Each record identifies the data provider and sportsbook and keeps the source record ID, retrieval timestamp, kickoff, source URL (when supplied), raw normalized fields and SHA-256 digest.

Tracked fields include:

- Game total and home spread, with the underdog and points received derived from the signed home spread.
- American odds/juice for the over, under and both spread sides.
- Over/under handle percentages and over/under ticket percentages as separate fields.
- Home/away spread handle percentages and home/away spread ticket percentages as separate fields.
- Reported or estimated dollar handle, with estimated amounts requiring an explicit method.
- Separate total-market and point-spread-market dollar handle when the source supplies it.
- Derived side-level dollar estimates (over, under, home spread, away spread) only when both market handle and that side's handle percentage are available. These are explicitly labeled derived estimates, not exact side-level reported dollars.
- Ticket count, when available.

Missing data stays null. It is never converted to zero. A percentage pair must be supplied together and reconcile to 100% within 1.5 percentage points. Dollar handle is tied to its named provider/sportsbook and must not be summed across books or providers.

## Market Intelligence Score

The initial score is an **unweighted evidence-coverage score**, not a prediction. It checks eight disclosed categories: current lines, opening lines, closing lines, over/under handle-plus-ticket splits, favorite/underdog handle-plus-ticket splits, reported dollar handle, multiple-book coverage, and freshness of current observations. Each category contributes equally. The score is intentionally not a market-direction score, model confidence, win probability or wager recommendation.

D.N.A. reports raw differences between its independently generated home-margin/game-total forecasts and the market consensus. It does not assign a composite alignment score until historical backtesting establishes calibrated weights.

## Market interpretation

The evaluator reports line movement from opening to current and closing snapshots, implied team totals, the underdog points, handle-versus-ticket divergence and reverse-line-movement flags. Reverse line movement is checked independently against both ticket majorities and handle majorities for totals and spreads. Handle and ticket signals remain separate. This is only a prompt to investigate; it is not proof of professional or "sharp" money, nor a guarantee of an outcome.

Fresh current lines are required and are limited to six hours old. Every record must be pre-kickoff and timezone-aware. Current lines are averaged across fresh books for a transparent arithmetic consensus; handle/ticket percentages are kept per sportsbook and are never pooled.

## Persistence and proof

Normalized observations are stored append-only with provider/source-record uniqueness and a SHA-256 content digest. Exact retries are idempotent; reusing a source record ID for changed content is rejected. SQLite and PostgreSQL migrations install update/delete rejection triggers.

## Current limitations

- This is a normalized ingestion/persistence and analytics foundation; it does not activate or purchase an odds feed.
- Provider-specific API clients, credentials, licensing review, polling schedules and source reliability calibration remain separate integration work.
- No live handle amounts or betting splits are claimed.
- The coverage score and interpretation thresholds are not outcome-calibrated.
- Market signals must remain supplementary to verified team strength, injuries, weather, coaching, usage, schedule and matchup evidence.
- Historical backtesting must compare models with and without market signals using time-ordered holdouts and proper scoring/calibration metrics before market signals can modify prediction weights.
