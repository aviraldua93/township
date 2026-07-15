# Retrospective — township-mvp

**Cleared:** 2026-07-15 13:57 · **Outcome:** MET (self-check SUMMARY PASS, independently verified)
**Branch:** goal/township-mvp (not merged/pushed/installed)

## Objective
Build `township`, a self-contained Copilot CLI skill adapting Gas Town's multi-agent
orchestration to Copilot CLI's native primitives — a "go-wide" first slice with a work
ledger, a watchdog, and a merge queue, plus a coordinator playbook.

## Delivered
- `scripts/ledger.py` — git-backed SQLite work ledger (CLI + Python API): idempotent
  `tw-xxxxx` task IDs, claim/update/list/show, persistence across process restart.
- `scripts/watchdog.py` — pure `patrol()` stale-task detector -> requeue/escalate action;
  documented `manage_schedule` wiring.
- `scripts/mergequeue.py` — Refinery-style gated queue: isolate-on-fail, gate
  short-circuit, injectable gate/merge runners (dry-run, no real gh).
- `scripts/worktree.py` — git worktree create/list/remove per worker.
- `scripts/township_selfcheck.py` — offline, no network/gh; real per-subsystem assertions
  via an assert_true helper.
- `SKILL.md` — coordinator playbook, Gas-Town->Copilot concept map, CLI reference,
  human-gate safety notes.
- `.claude-plugin/plugin.json` — township v0.1.0.

## Concept mapping realized
Mayor->coordinator playbook; Polecats->background task agents; Hooks->git worktrees;
Beads->SQLite ledger; Convoys/Wisps->the goal skill; Deacon/Witness->manage_schedule
watchdog; Refinery->gh-gated merge queue.

## Final evidence (independent evaluator pass)
- `python scripts/township_selfcheck.py` -> PASS ledger / watchdog / mergequeue / worktree
  -> SUMMARY PASS, exit 0.
- plugin.json valid JSON (v0.1.0); banned-token scan empty; imports stdlib-only; no
  gh/network in the self-check; self-check logic confirmed non-trivial.

## Commits
f3ef5e5 (ledger), ef08c4e (watchdog), bd4ec50 (mergequeue), 792134e (worktree),
f7ca0f8 (SKILL.md), 4a04704 (integration); 062bdaa (activation).

## Constraints honored
Python + stdlib only; no tmux/Go/Dolt; Windows-safe (pathlib); no real network/PR/merge
side effects; neutral original naming (no banned tokens); self-check assertions not weakened.

## Follow-ups (out of scope for this slice)
- Live worker dispatch: background `task` agents claiming from the ledger end-to-end
  (currently documented in SKILL.md, not wired live).
- Watchdog on a real `manage_schedule` patrol cadence.
- Merge queue against real `gh` PRs with a human gate before any real merge.
- Install to ~/.copilot/skills and smoke-test the coordinator; publish to a gim-home repo.
- No friction entries logged this run.
