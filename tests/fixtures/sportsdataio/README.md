# SportsDataIO replay fixtures

These fixtures are deterministic, synthetic test records shaped to exercise the
SportsDataIO-to-D.N.A. ingestion adapter. They are **not** captured NFL data, do not
represent a real player, and must not be used for fantasy recommendations.

The fixed scenario exercises:
- a provider player ID resolved only through an explicit crosswalk;
- a team assignment and completed trade to a new team;
- a Questionable injury report;
- a depth-chart starter designation;
- an explicit inactive declaration; and
- a weekly fantasy projection.

The replay test fixes the retrieval timestamp and verifies the evidence categories,
normalized values, source attribution, payload hashes, and fetch order. It requires no
provider credentials or network access.
