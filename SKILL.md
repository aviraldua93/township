# township

A Copilot CLI skill for coordinating multiple workers with native CLI primitives. It is inspired by the Gas Town architecture, but all commands and identifiers here use neutral names: coordinator, worker, task, workspace, watchdog, and merge queue.

## Concept mapping

| Source concept | Copilot CLI primitive used by township |
| --- | --- |
| Coordinator ("Mayor") | Lead skill/playbook that plans, dispatches, supervises, and lands work |
| Workers ("Polecats") | Background `task` agents with persistent identity recorded in the ledger and isolated git worktrees |
| Handoffs/mailboxes | `write_agent` and `read_agent` messages between coordinator and workers |
| Persistent worker storage ("Hooks") | Git worktrees plus durable files under `audits/` |
| Work ledger ("Beads") | Git-backed SQLite task ledger managed by `scripts/ledger.py` |
| Durable worker loop ("Convoys/Wisps") | Reuse the existing `goal` skill pattern at `~/.copilot/skills/goal` for each worker contract |
| Watchdog ("Deacon/Witness") | `scripts/watchdog.py` patrols, scheduled by `manage_schedule` |
| Merge queue ("Refinery") | `scripts/mergequeue.py` with `gh`-style verification gates and human-controlled merge action |

## Starting a township

1. Register the workspace by committing this skill and keeping `.township/ledger.db` or `.township/mergequeue.json` with the repository when persistence is wanted.
2. Add tasks to the ledger with `scripts/ledger.py add`.
3. Assign or claim tasks for worker identities.
4. Create one worktree per claimed task with `scripts/worktree.py create`.
5. Dispatch background `task` agents from the coordinator. Give each worker its task id, worktree path, ledger id, and a small `goal` contract. Workers are session-ephemeral; their durable identity is the ledger row plus worktree branch.
6. Use `write_agent` for handoffs and `read_agent` for worker status. Keep handoff summaries in the ledger description or in durable `audits/` notes when they must survive sessions.
7. Schedule watchdog patrols with `manage_schedule` using a recurring prompt such as: run `python scripts/watchdog.py --db .township/ledger.db patrol --stale-minutes 30`, inspect the JSON actions, requeue stale tasks or escalate to a human.
8. Land finished work through the merge queue. Enqueue the task and PR number, run gates, isolate failures, and require a human gate before any real merge command is executed.

## Coordinator playbook

- **Plan:** break work into ledger tasks with clear titles, descriptions, and priorities.
- **Dispatch:** assign each task to a worker id, create a worktree branch `worker/<task-id>`, then launch a background `task` agent in that worktree.
- **Supervise:** poll only when necessary with `read_agent`; prefer mailbox updates through `write_agent`. Update ledger status to `in_progress`, `blocked`, or `done` as evidence arrives.
- **Recover:** let the watchdog produce structured actions. `requeue` means clear the worker assignment or assign a replacement; `escalate` means ask a human coordinator to inspect the task.
- **Integrate:** enqueue completed task PRs, run configured gates, isolate failures, and continue processing later candidates.
- **Persist:** use the `goal` skill's durable contract/checkpoint pattern for any worker expected to run beyond one turn. Do not implement a second loop engine inside township.

## CLI reference

### Ledger

```powershell
python scripts\ledger.py --db .township\ledger.db add --title "Implement parser" --desc "Build parser slice" --priority 1
python scripts\ledger.py --db .township\ledger.db claim tw-a1b2c3 --worker worker-1
python scripts\ledger.py --db .township\ledger.db update tw-a1b2c3 --status in_progress
python scripts\ledger.py --db .township\ledger.db list --status pending
python scripts\ledger.py --db .township\ledger.db show tw-a1b2c3
python scripts\ledger.py --db .township\ledger.db assign --worker worker-2
```

Statuses are `pending`, `claimed`, `in_progress`, `blocked`, and `done`. Task ids are deterministic short slugs beginning with `tw-`.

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

`patrol()` is pure and returns JSON-compatible actions like `{"task":"tw-a1b2c3","action":"requeue","reason":"..."}`. Wire it to `manage_schedule` as a recurring coordinator prompt; scheduling is intentionally outside the Python logic so it remains unit-testable.

### Merge queue

```powershell
python scripts\mergequeue.py --queue .township\mergequeue.json enqueue tw-a1b2c3 --pr 42 --gate "python scripts\township_selfcheck.py"
python scripts\mergequeue.py --queue .township\mergequeue.json process --dry-run
```

`process_queue(candidates, run_gate, do_merge)` accepts injected functions for tests. The CLI records `merged` for passing dry-run candidates and `isolated` for failing candidates.

## Safety and human gates

- The self-check never calls the network, creates PRs, or invokes `gh`.
- Do not push, merge, or auto-merge real repositories from township without an explicit human gate.
- Keep merge commands dry-run by default. If a team adds a real merge function, require a human approval step immediately before it.
- Keep worker branches and ledger state reviewable in git.
- Use neutral task and worker identifiers only. Do not put personal names, secrets, or internal codenames in task titles, branch names, queue entries, or scheduled prompts.

## Validation

Run these commands before publishing changes:

```powershell
python scripts\township_selfcheck.py
python -c "import json;json.load(open('.claude-plugin/plugin.json'))"
$pattern = ('jay'+'pete')+'|'+('jay'+'pete'+'z')+'|'+('g'+'brain')+'|'+('j'+'p-'); Get-ChildItem -Recurse -File | Select-String -Pattern $pattern -CaseSensitive:$false
```

The final command should produce no output.
