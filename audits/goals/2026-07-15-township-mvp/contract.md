# Goal — township-mvp

State: CLEARED — MVP met; superseded by township-e2e (2026-07-15 13:57)

## 1. Objective
Build `township`: a self-contained Copilot CLI skill that adapts Gas Town's multi-agent
orchestration to Copilot CLI's OWN native primitives (background `task` agents,
`write_agent`/`read_agent`, `manage_schedule`, git worktrees) — no tmux, Go, or Dolt.
Ship a first "go-wide" slice with THREE working subsystems plus a coordinator playbook:
1. a git-backed **work ledger** (issue/task store with a CLI),
2. a **watchdog** (stall detection + recovery signaling, driven by `manage_schedule`),
3. a **merge queue** (PR queue with `gh` verification gates).

## 2. Stopping condition (runnable / transcript-verifiable)
- `python scripts/township_selfcheck.py` exits 0 — it exercises ALL THREE subsystems
  end-to-end against throwaway temp git repos (ledger add/claim/update/list + persistence
  across process restarts; watchdog flags a stalled worker and emits a recovery action;
  merge queue admits a passing candidate and rejects/isolates a failing one) with NO real
  network calls and NO real PR creation (dry-run / fakes only).
- `python -c "import json;json.load(open('.claude-plugin/plugin.json'))"` exits 0.
- `SKILL.md` documents the coordinator playbook + all three subsystems and the
  Gas-Town-concept -> Copilot-primitive mapping.
- Banned-name scan finds nothing (see Constraints).

## 3. Validation loop
- `python scripts/township_selfcheck.py`
- `python -c "import json;json.load(open('.claude-plugin/plugin.json'))"`
- banned-name grep over the tree (see Forbidden moves)

## 4. Inputs to read first
- The Gas Town concept map (from this session's notes): Mayor->coordinator,
  Polecats->background task agents, Hooks->git worktrees, Beads->git-backed ledger,
  Convoys/Wisps->the `goal` skill, Deacon/Witness->manage_schedule watchdog,
  Refinery->gh PR merge queue.
- The existing `goal` skill at ~/.copilot/skills/goal (reuse its durable-loop pattern
  for each worker; do NOT reinvent it).
- Copilot CLI tools available to the skill: background `task` agents, `write_agent`/
  `read_agent`, `manage_schedule` (create/list/stop/wakeup), git worktree.

## 5. Constraints
- Pure Python 3 + stdlib (sqlite3, subprocess, json, argparse, pathlib). git and gh are
  the ONLY external CLIs. Must run on Windows (pathlib, no bash-isms in scripts).
- Ledger ops are idempotent and deterministic; state persists in a git-committable file
  (SQLite or JSON) under the workspace.
- NEUTRAL, ORIGINAL terminology for the skill's own identifiers/commands — worker,
  task/ledger, workspace, coordinator, watchdog, merge-queue. Gas Town's flavor lexicon
  (polecat, bead, rig, mayor, convoy, deacon, refinery) may be referenced in prose as
  "inspired by" but must NOT be the skill's required command names.
- Reuse the `goal` skill's two-tier memory idea for durability; don't duplicate it.

## 6. Forbidden moves
- No tmux, Go, or Dolt dependency.
- No real network side effects in the self-check: no real `gh` PR creation, no real agent
  dispatch — simulate with fakes / `--dry-run`.
- No auto-merge into any real repo. No pushing township anywhere yet.
- Banned tokens from the confirmed user prompt must not appear anywhere in the tree;
  keep names neutral, avoid third-party personal names, and use plain ASCII.
- Do NOT weaken/skip self-check assertions to pass.

## 7. Checkpoint cadence
One checkpoint per subsystem, in order: ledger -> watchdog -> merge-queue -> coordinator
SKILL.md -> final integration self-check. Rerun the validation loop after each; auto-pause
after two consecutive failures on the same subsystem.

## Execution context
- cwd: C:\Users\aviraldua\dev\township  (branch: main; git-init'd, no commits yet)
- runtime: Python 3.12, git, gh (Windows)
- Baseline 2026-07-15 13:38: greenfield repo, scripts/township_selfcheck.py does not yet
  exist -> stopping condition NOT met (expected for a fresh build).

