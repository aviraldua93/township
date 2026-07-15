---
name: township
version: 0.2.0
description: >
  Coordinate multiple Copilot CLI worker tasks in parallel toward one goal using native
  CLI primitives: a task ledger, isolated git worktrees per worker, a stall watchdog, and
  a gated merge queue that merges only passing work into a local integration branch
  (remote push / PR stay human-gated). Use when fanning out independent tasks across
  parallel workers and integrating their results safely. Triggers include "township",
  "run township", "coordinate workers", "fan out tasks", "parallel workers",
  "orchestrate workers", and "merge queue".
---

# township

A Copilot CLI skill for coordinating multiple workers with native CLI primitives. It uses neutral names: coordinator, worker, task, workspace, watchdog, and merge queue.

## Live coordinator loop

The live loop is implemented by `scripts\orchestrator.py` and is fully testable offline:

1. **Dispatch:** `run_town(...)` reads pending ledger tasks up to the concurrency limit.
2. **Worktree:** each task gets a worker branch and git worktree through `scripts\worktree.py`.
3. **Execute:** the configured executor runs the task in that worktree.
4. **Heartbeat:** the ledger records `claimed`, `in_progress`, `heartbeat_at`, results, and final status.
5. **Gate:** completed worker branches enter `scripts\mergequeue.py`; each task gate command runs locally.
6. **Local merge:** passing candidates merge into a local `integration` branch created from the chosen base ref.
7. **Isolation:** failing gates mark the task and queue entry `isolated`; the branch is not merged.
8. **Resume:** rerunning the loop drains remaining actionable ledger rows and skips already merged or isolated work.

No network, remote push, pull request creation, or remote merge is part of the coordinator loop.

## Executor interface

`scripts\executor.py` defines the worker executor protocol:

```python
run(task: dict, worktree_path: str | Path) -> dict
```

The result is JSON-safe and includes `status` (`done` or `failed`), command details, exit code, stdout, and stderr.

### LocalCommandExecutor

`LocalCommandExecutor` reads `task["command"]`, runs it as a subprocess with `shell=True` inside the task's git worktree, captures stdout/stderr, and returns `done` only for exit code 0. This executor is the default and works offline.

### CopilotAgentExecutor adapter concept

A future `CopilotAgentExecutor` is a coordinator-side adapter, not a pure Python implementation. The coordinator would dispatch a background `task` agent, pass it the task id, ledger path, worktree path, branch, and worker goal contract, then translate `read_agent` results into the same result dict shape. A Python script cannot call the Copilot CLI `task` tool by itself, so this adapter must live in the lead agent/coordinator layer.

## Watchdog cadence

`run_town(...)` calls `watchdog.patrol()` every cycle before dispatch. Stale `in_progress` tasks with a worker are requeued to `pending` and can be picked up by a fresh worker. Stale rows without enough ownership evidence are escalated to `blocked`. For long-running real towns, schedule the same patrol command through the CLI scheduler as a recurring coordinator prompt.

## Merge queue and gates

The merge queue stores local candidates in `.township\mergequeue.json`. Gates are shell commands from the task record (`gate`, either one command or a JSON list). A nonzero gate isolates that task and processing continues with later candidates. Passing gates call the local merge function, which checks out or creates `integration` and runs a local git merge of the worker branch.

## Human gate for real side effects

Autopilot may create local worktrees, local branches, local commits, local queue files, and local `integration` merges. A human gate is required for any remote push, `gh` pull request, remote merge, production branch update, or merge into a real shared branch. Township docs and tests never run those operations.

## Starting a township

1. Register the workspace by keeping `.township\ledger.db` or `.township\mergequeue.json` with the repository when persistence is wanted.
2. Add tasks to the ledger with `scripts\ledger.py add --command ...`.
3. Run `scripts\orchestrator.py` with the target repo, ledger, base ref, and integration branch.
4. Inspect the ledger, worker branches, and local `integration` branch before any human-approved remote action.

## CLI reference

### Ledger

```powershell
python scripts\ledger.py --db .township\ledger.db add --title "Implement parser" --desc "Build parser slice" --priority 1 --command "python -c \"open('parser.txt','w').write('done')\""
python scripts\ledger.py --db .township\ledger.db claim tw-a1b2c3 --worker worker-1
python scripts\ledger.py --db .township\ledger.db update tw-a1b2c3 --status in_progress
python scripts\ledger.py --db .township\ledger.db requeue tw-a1b2c3
python scripts\ledger.py --db .township\ledger.db list --status pending
python scripts\ledger.py --db .township\ledger.db show tw-a1b2c3
python scripts\ledger.py --db .township\ledger.db assign --worker worker-2
```

Statuses are `pending`, `claimed`, `in_progress`, `blocked`, `done`, and `isolated`. Task ids are deterministic short slugs beginning with `tw-`.

### Executor

```powershell
python scripts\executor.py --worktree C:\path\to\worktree --command "python -c \"open('result.txt','w').write('ok')\""
```

### Orchestrator

```powershell
python scripts\orchestrator.py --repo C:\path\to\repo --db C:\path\to\repo\.township\ledger.db --base main --integration integration --concurrency 2
python scripts\orchestrator.py --repo C:\path\to\repo --base main --max-tasks 1
```

Use `--max-tasks` or `--max-cycles` only for test interruption/resume scenarios.

### Worktrees

```powershell
python scripts\worktree.py --repo C:\path\to\repo create tw-a1b2c3 --base main
python scripts\worktree.py --repo C:\path\to\repo list
python scripts\worktree.py --repo C:\path\to\repo remove tw-a1b2c3
```

Worktrees live under `.township\worktrees\<task-id>` and branches are named `worker/<task-id>`.

### Watchdog

```powershell
python scripts\watchdog.py --db .township\ledger.db patrol --stale-minutes 30
```

`patrol()` is pure and returns JSON-compatible actions like `{"task":"tw-a1b2c3","action":"requeue","reason":"..."}`.

### Merge queue

```powershell
python scripts\mergequeue.py --queue .township\mergequeue.json enqueue tw-a1b2c3 --pr 42 --gate "python scripts\township_selfcheck.py"
python scripts\mergequeue.py --queue .township\mergequeue.json process --dry-run
```

The standalone merge queue CLI remains dry-run oriented. The real local merge function is wired by `scripts\orchestrator.py`.

## Validation

Run these commands before publishing changes:

```powershell
python scripts\township_e2e.py
python scripts\township_selfcheck.py
python -c "import json;json.load(open('.claude-plugin/plugin.json'))"
$pattern = ('jay'+'pete')+'|'+('jay'+'pete'+'z')+'|'+('g'+'brain')+'|'+('j'+'p-'); Get-ChildItem -Recurse -File -Exclude *.pyc | Select-String -Pattern $pattern -CaseSensitive:$false
```

The final command should produce no output.
