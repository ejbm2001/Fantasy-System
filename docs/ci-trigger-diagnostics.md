# CI trigger diagnostics

Last checked: 2026-12-02

## Current state

- Quality workflow: `.github/workflows/quality.yml`.
- Push trigger includes `feature/**` and `foundation/**` branches.
- Pull-request trigger includes `main` and `foundation/**` base branches.
- Prediction-proof PR #2 targets `foundation/phase-0-1`, so its base branch matches the configured pull-request filter.
- GitHub returned no workflow runs for the feature branch head `30a75aa05b6b0f380f13e77dd4ecb07dfdd719cb`, for either `push` or `pull_request`; the commit status API also returned no statuses.

## Verification boundary

A documentation-only commit is being used to create a fresh push event on `feature/prediction-proof-ledger`. This is a trigger diagnostic, not a substitute for a green test run. Verify the new commit's workflow run and all job results before treating the branch as tested. If no run appears, inspect repository Actions settings and workflow enablement in GitHub's UI; the connected GitHub integration does not expose a workflow-dispatch action here.

Do not merge or deploy while the feature branch remains unverified.
