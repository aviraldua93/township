# Checkpoints — township-e2e

## Checkpoint 0 — 2026-07-15 13:57 (baseline)
- **Slice:** baseline before end-to-end build.
- **State:** four subsystems (ledger/watchdog/mergequeue/worktree) + selfcheck PASS from
  township-mvp. No orchestrator loop; `scripts/township_e2e.py` absent.
- **Validation:** stopping condition NOT met (expected for a fresh slice).
- **Remaining:** executor, orchestrator loop, watchdog/resume wiring, e2e test, SKILL.md
  live docs, install + smoke, final validation.
- **Blocked?** no.
