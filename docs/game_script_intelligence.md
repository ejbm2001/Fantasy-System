# Game Script Intelligence

The module creates pregame scenario hypotheses from fresh, verified market total and spread evidence, then compares the highest-weight hypothesis with the observed postgame scoring environment.

The scenario weights are transparent heuristics, not calibrated game probabilities. Every forecast is marked uncalibrated and `decision_eligible=False`; it cannot influence lineup, waiver, or projection decisions until validated against a held-out historical dataset and calibrated through the Prediction Ledger.

Stale, future-dated, inferred, conflicted, or out-of-range evidence fails closed.
