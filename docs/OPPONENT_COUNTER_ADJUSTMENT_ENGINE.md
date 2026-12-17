# D.N.A. Opponent Counter-Adjustment Engine

## Purpose
`dna/opponent_counter.py` models a sourced chain from an offensive trigger (injury, depth-chart promotion, usage change or coaching change) to an observed defensive adjustment and then to an observed or explicitly uncertain offensive countermeasure.

## Defensive response categories
Box count, run front, blitz rate, pressure package, coverage shell, bracket/double coverage, man/zone mix, spy/contain, personnel package and other sourced responses.

## Evidence contract
Each defensive adjustment records game and team identities, triggering event, response, directional effect on the offense, source, observation/retrieval timestamps, affected player IDs, comparison window, sample size, confidence and caveat. Each offensive countermeasure must reference an existing adjustment and match its game and offensive team. It must occur after the adjustment.

## Decision safeguards
- No automatic assumption that an injury causes a stacked box, blitz, bracket or coverage shift.
- No assumption that a plausible offensive answer was actually used or succeeded.
- Historical responses are not transferred to an upcoming opponent without comparable scheme/personnel evidence.
- Game state, down-and-distance, personnel, coaching changes, injuries and opponent quality remain relevant confounders.
- A chain is ready only when a verified countermeasure is linked; projected, assumed or unknown countermeasures remain visible but do not satisfy coverage. Missing verified countermeasure evidence and orphan records block readiness.
- Unknown, projected and assumed evidence remain distinct; no fantasy-point or win-probability deltas are generated.

## Limitations
Caller-supplied evidence only. Film/charting, tracking, play-by-play and defensive tendency feeds are not connected. This module creates a reviewable evidence chain, not an automated game-plan forecast.
