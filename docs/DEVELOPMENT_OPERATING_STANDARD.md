# D.N.A. Accelerated Development Operating Standard

This standard applies to all ongoing D.N.A. development and acceptance work.

## Default execution approach

1. **Batch related work.** Group changes that share a subsystem or dependency into coherent implementation batches.
2. **Parallelize independent work.** Inspect, implement, or validate independent modules concurrently when doing so does not create conflicting writes or hide dependencies.
3. **Minimize unnecessary approval pauses.** Continue authorized engineering work across the active development branch without asking for confirmation after each routine step. Ask only when a decision changes product scope, creates material cost or risk, requires credentials/permissions, or crosses an approval boundary.
4. **Fix failures promptly.** Inspect failing CI job logs, identify the root cause, make the smallest safe correction, and rerun the affected checks.
5. **Test continuously.** Run focused tests for changed behavior, then the full applicable suite, migrations, lint/format, dependency audit, and database integrity checks.
6. **Maintain a completion ledger.** Every progress report must distinguish implemented work, tests actually executed and passed, tests failed or pending, unresolved gaps, and external blockers.
7. **Preserve evidence.** Record relevant commit identifiers, CI run identifiers, test results, and provenance. Do not describe a test as passed unless its result is visible and successful.
8. **Prefer safe, reversible changes.** Work on the authorized development/acceptance branch, keep changes reviewable, and preserve tenant isolation, immutable decision proof, and fail-closed safety behavior.

## Verification and reporting rules

- Distinguish specification, implementation, local/CI verification, live-provider verification, and production operation. They are not interchangeable.
- Never infer real-time readiness, calibrated predictive accuracy, or production readiness from passing unit tests alone.
- Treat synthetic fixtures as test data only; never as live NFL or provider evidence.
- Report pending, cancelled, skipped, and failed checks accurately.
- Keep a concise ledger with these headings: **Implemented**, **Verified**, **Pending/Failed**, **Open Gaps**, and **External Blockers**.

## Approval boundary

- No merge, deployment, production release, credential rotation, or irreversible external action without the user's explicit approval.
- Routine implementation and testing within the authorized development branch may proceed without repeated approval.
- This standard accelerates the work; it never waives security, data-integrity, evidence-quality, or test requirements.
