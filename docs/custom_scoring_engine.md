# Custom League Scoring Engine

D.N.A. now supports deterministic custom scoring from verified stat lines instead of silently substituting standard PPR. A configuration fingerprint binds every scored projection to the exact league rules. Required stats, threshold bonuses, points-allowed tiers, negative values, and per-occurrence bonuses are explicit. Missing stats, stale evidence, or a scoring-hash mismatch fail closed.

The engine is currently a tested scoring primitive. Yahoo stat-ID normalization and provider-specific stat projection ingestion are not yet connected end-to-end; no custom-scored recommendation is promoted to production on this module alone.
