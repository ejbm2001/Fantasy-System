# D.N.A. Operator Acceptance Checklist

Last updated: 2026-12-30

This checklist separates automated repository verification from operator-run staging acceptance. A checked item requires saved, sanitized evidence tied to the exact tested commit. Never mark an item complete based only on fixtures, mocked provider responses, or a green unit-test workflow.

## Safety prerequisites

- [ ] Deploy the exact reviewed commit to a dedicated staging environment, never production.
- [ ] Provision a disposable staging database and verify migrations and backup/restore before testing.
- [ ] Create two distinct test identities (A and B) with separate OAuth/provider accounts where supported.
- [ ] Use only short-lived credentials injected through the approved secret manager or protected CI secrets. Never paste tokens into chat, source, issues, or logs.
- [ ] Record environment identifier, commit SHA, test timestamp, and sanitized result artifact. Do not record secrets or full provider payloads containing personal data.
- [ ] Confirm all test endpoints are read-only unless a test explicitly names a disposable staging write.

## Tenant and league isolation

Use two independent test identities and two independent test leagues. Do not substitute the user's production leagues.

- [ ] Identity A can read only A's provider connection, league, roster, settings, matchup, waiver pool, and decision history.
- [ ] Identity B can read only B's provider connection, league, roster, settings, matchup, waiver pool, and decision history.
- [ ] Attempt to request B's league using A's authenticated session; expect authorization denial and no data leakage.
- [ ] Attempt to request A's league using B's authenticated session; expect authorization denial and no data leakage.
- [ ] Verify cached snapshots, prediction records, outcome records, exports, and audit events remain tenant-scoped.
- [ ] Verify an identifier collision across tenants cannot resolve to the other tenant's player, team, or league record.
- [ ] Verify all denied attempts are auditable without logging credentials or sensitive payloads.

Pass only if both directions deny access and no response, cache entry, or persisted decision crosses tenant boundaries.

## Provider truth and decision safety

For each test league, compare the imported data with the provider UI/API at the same timestamp.

- [ ] League ID, season, team ID, roster, scoring settings, lineup slots, opponent, standings, and waiver availability match the provider.
- [ ] Snapshot provenance, retrieval timestamp, completeness, freshness, and player identity are visible.
- [ ] Missing, stale, conflicting, unverified, or unknown data blocks consequential recommendations.
- [ ] Played, ruled-out, bye-week, ineligible, and unavailable players are excluded from actionable choices.
- [ ] FLEX eligibility and slot constraints match provider rules; no lineup or transaction is submitted by the test.
- [ ] Add/drop suggestions require the candidate to be in the exact league's verified available pool and the drop candidate to be on the user's current roster.
- [ ] Waiver top-five output covers the complete candidate pool and labels rostered/taken/available states correctly.
- [ ] A rejected or blocked decision is not stored or displayed as an approved recommendation.

## Player identity review

- [ ] Run the public identity bridge import in staging and verify the source revision validator (ETag/Last-Modified, or content digest fallback) is recorded.
- [ ] Confirm candidate imports do not create resolver-visible crosswalks automatically.
- [ ] Confirm ambiguous provider IDs, unknown GSIS anchors, and conflicts remain quarantined or rejected.
- [ ] Approve one safe test candidate only through an authenticated, authorized reviewer workflow and verify the append-only approval record.
- [ ] Confirm an approval cannot be duplicated, silently edited, or used to override an existing conflicting mapping.

## Prediction proof and calibration

- [ ] Capture prospective predictions before kickoff with immutable input digest, model version, timestamp, and evidence provenance.
- [ ] Keep fixture/synthetic predictions and read-only feed previews out of live accuracy metrics.
- [ ] Do not score an outcome until an independent authoritative source confirms game finality and the correction/settlement policy permits scoring.
- [ ] Reconcile a final result exactly once; corrections require a new append-only adjudication event with reviewer and rationale.
- [ ] Report sample size, coverage, calibration metrics, uncertainty, and model version. Do not label probabilities calibrated without sufficient prospective validation.

## External dependencies and current blockers

- Yahoo: requires approved Fantasy Sports API access, app credentials, and OAuth entitlement. A token is configured only in protected secret storage. OAuth consent alone does not prove league-data entitlement.
- Staging: requires a separately deployed staging API, disposable database, staging JWT, and sanitized smoke-test evidence.
- Paid NFL providers: require the correct subscription entitlement, approved data rights, protected API key, and reviewed player-ID crosswalk coverage.
- Calibration: requires prospective predictions and independently authoritative final outcomes over a meaningful sample.

## Release decision

- [ ] All automated CI jobs pass on the exact candidate commit.
- [ ] All operator checks above are complete with retained sanitized evidence.
- [ ] No unresolved critical/high security, data-integrity, identity, or decision-safety findings remain.
- [ ] Product owner explicitly approves the release decision.

Until every required gate is evidenced and approved, the release state is **development / controlled staging only**. No production deployment, automatic lineup change, waiver claim, or roster write is authorized by this checklist.
