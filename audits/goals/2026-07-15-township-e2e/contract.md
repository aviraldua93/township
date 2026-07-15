# Goal — township-e2e (AUTOPILOT)

State: active — checkpoint 2 orchestrator and watchdog wiring complete (2026-07-15 14:04)

## 1. Objective
Finish `township` end-to-end: turn the four verified subsystems (ledger, watchdog,
merge-queue, worktree) into a WORKING orchestration loop that dispatches workers,
supervises them, and lands their work — fully exercised by an offline end-to-end test —
then install the skill locally and smoke-test the coordinator. Run autonomously (autopilot):
do NOT stop for per-step approval; only pause on a hard blocker, budget exhaustion, or two
consecutive same-slice failures.

## 2. Stopping condition (runnable / transcript-verifiable)
ALL of the following, in one final validation pass:
- `python scripts/township_e2e.py` exits 0 — drives the coordinator over a throwaway temp
  git repo + seeded ledger of N>=3 tasks to completion: each task runs in its own worktree
  via a pluggable executor, its branch is gated then merged into a local `integration`
  branch, an injected stalled worker is detected+requeued by the watchdog, and a
  task whose gate fails is isolated (not merged). Asserts: every non-isolated task ends
  `done` and merged; the isolated task is NOT on integration; the loop is idempotent
  (re-run is a no-op) and resumable (interrupt + resume drains the rest). NO network,
  NO real gh, NO real remote.
- `python scripts/township_selfcheck.py` exits 0 (no regression of the four subsystems).
- `python -c "import json;json.load(open('.claude-plugin/plugin.json'))"` exits 0.
- Skill installed at `~/.copilot/skills/township` (SKILL.md + .claude-plugin/plugin.json +
  scripts present) and a smoke check confirms SKILL.md documents the live loop + CLI.
- Banned-name scan empty (see Forbidden).

## 3. Validation loop
- `python scripts/township_e2e.py`
- `python scripts/township_selfcheck.py`
- `python -c "import json;json.load(open('.claude-plugin/plugin.json'))"`
- banned-name grep over the tree

## 4. Inputs to read first
- audits/goals/2026-07-15-township-mvp/contract.md + the four existing scripts
  (ledger.py, watchdog.py, mergequeue.py, worktree.py) and SKILL.md.
- The existing `goal` skill (~/.copilot/skills/goal) for the durable-loop pattern.

## 5. Constraints
- Pure Python 3 + stdlib (sqlite3, subprocess, json, argparse, pathlib, tempfile,
  datetime, concurrent.futures ok). git is the only external CLI in tests; gh only behind
  a documented human gate, never in tests. Windows-safe (pathlib, no bash-isms).
- Workers are dispatched through a PLUGGABLE EXECUTOR interface. Default/local executor =
  run a shell command as a subprocess in the task's worktree (fully testable offline). The
  Copilot background-`task`-agent executor is documented in SKILL.md as an adapter (the
  coordinator/agent dispatches it), since a Python script cannot call the task tool.
- Merge-queue merges are LOCAL git merges into an `integration` branch only. Any REMOTE
  push/PR/merge is human-gated and never executed by tests or autopilot.
- Reuse existing subsystems; do not fork or duplicate them. Keep selfcheck green.
- Deterministic, idempotent, resumable orchestrator. Neutral original naming.

## 6. Forbidden moves
- No real remote side effects: no push, no `gh` PR create/merge, no network in tests.
- No auto-merge into any real/remote repo (local temp `integration` branch only).
- No tmux/Go/Dolt; no pip installs; no third-party deps.
- Banned tokens anywhere (case-insensitive): jaypete, jaypetez, gbrain, jp-, and no
  third-party personal names. Plain ASCII.
- Do NOT weaken/skip e2e or selfcheck assertions to pass. Do NOT push township to any
  remote. Installing to ~/.copilot/skills/township IS allowed (local, expected).

## 7. Checkpoint cadence (autopilot)
Slices: (1) pluggable executor + local worker runner; (2) orchestrator loop
(dispatch->worktree->execute->heartbeat->gate->merge) with concurrency; (3) watchdog +
resume/idempotency wired into the loop; (4) township_e2e.py; (5) SKILL.md live-loop docs +
bump plugin.json to 0.2.0; (6) install to ~/.copilot/skills + smoke test; (7) final
validation. Rerun the validation loop after each slice; auto-pause after two consecutive
failures on the same slice. Budget: stop and report if not converged after ~12 checkpoints
or a hard blocker.

## Execution context
- cwd: C:\Users\aviraldua\dev\township (branch: goal/township-mvp; continue here)
- runtime: Python 3.12, git (Windows)
- Baseline 2026-07-15 13:57: four subsystems + selfcheck PASS; no orchestrator loop yet;
  scripts/township_e2e.py does not exist -> stopping condition NOT met (expected).
