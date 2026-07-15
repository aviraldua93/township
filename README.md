<p align="center"><img src="hero.svg" alt="township" width="800" /></p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-22c55e" alt="License MIT" /></a>
  <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-3b82f6" alt="Platform" />
  <img src="https://img.shields.io/badge/Python%203-Zero%20Dependencies%20%28stdlib--only%29-8b5cf6" alt="Python 3 zero dependencies" />
  <img src="https://img.shields.io/badge/Version-0.2.0-22c55e" alt="Version 0.2.0" />
  <img src="https://img.shields.io/badge/GitHub-Copilot%20CLI-3b82f6" alt="GitHub Copilot CLI" />
  <a href="https://github.com/aviraldua93/township/issues"><img src="https://img.shields.io/github/issues/aviraldua93/township" alt="GitHub issues" /></a>
</p>

# township

township is a Copilot-CLI-native multi-agent orchestration system. One coordinator fans out work to many workers, gives each worker an isolated git worktree, watches heartbeats, and locally merges only passing work through a gated merge queue.

```mermaid
graph LR
    C[Coordinator] --> W1[Worker A]
    C --> W2[Worker B]
    C --> W3[Worker C]
    W1 --> T1[Isolated worktree]
    W2 --> T2[Isolated worktree]
    W3 --> T3[Isolated worktree]
    T1 --> Q[Merge Queue]
    T2 --> Q
    T3 --> Q
    Q --> G{Gate passes?}
    G -->|yes| I[integration branch]
    G -->|no| X[isolated]
    style C fill:#172554,stroke:#3b82f6,color:#e5e7eb
    style W1 fill:#111827,stroke:#3b82f6,color:#e5e7eb
    style W2 fill:#111827,stroke:#8b5cf6,color:#e5e7eb
    style W3 fill:#111827,stroke:#22c55e,color:#e5e7eb
    style Q fill:#2e1065,stroke:#8b5cf6,color:#e5e7eb
    style I fill:#052e16,stroke:#22c55e,color:#e5e7eb
    style X fill:#3f1d1d,stroke:#f87171,color:#e5e7eb
```

## The Problem

Copilot CLI is powerful as a single operator, but larger work benefits from safe parallelism. Without a coordinator, parallel tasks can collide in the same checkout, lose progress when a worker stalls, or merge unreviewed changes into shared branches.

## The Solution

township adds a local control plane around Copilot CLI work:

- a durable SQLite ledger for tasks, ownership, status, and heartbeats
- per-task worker branches and isolated git worktrees
- a watchdog that requeues stale work or blocks unsafe rows
- a gated merge queue that tests candidates before local integration
- a human gate for network side effects such as push, PR creation, or remote merge

## How it works

The coordinator loop is:

1. Dispatch: read pending ledger tasks up to the concurrency limit.
2. Worktree: create a worker branch and isolated worktree for each task.
3. Execute: run the configured executor in the worker worktree.
4. Heartbeat: record claimed, in_progress, heartbeat_at, result, stdout, and stderr.
5. Watchdog: patrol stale tasks and either requeue or block them.
6. Gate: run task gate commands before accepting a candidate.
7. Local merge: merge passing worker branches into a local integration branch.

Failing gates are marked isolated and do not merge.

## Quickstart

```powershell
python scripts\township_selfcheck.py
python scripts\township_e2e.py
```

Both commands are stdlib-only and run offline.

## Architecture

| Subsystem | Script | Role |
| --- | --- | --- |
| Ledger | `scripts\ledger.py` | SQLite task store, claiming, status updates, requeue, and listing. |
| Watchdog | `scripts\watchdog.py` | Detects stale work and chooses requeue or block actions. |
| Merge queue | `scripts\mergequeue.py` | Stores candidates, evaluates gates, and isolates failures. |
| Worktrees | `scripts\worktree.py` | Creates, lists, and removes per-task git worktrees and worker branches. |
| Executor | `scripts\executor.py` | Runs a task command inside its worktree and returns JSON-safe results. |
| Orchestrator | `scripts\orchestrator.py` | Coordinates dispatch, heartbeat, watchdog, gates, and local integration. |
| Self-check | `scripts\township_selfcheck.py` | Fast validation for ledger, watchdog, queue, and plugin metadata. |
| End-to-end | `scripts\township_e2e.py` | Offline integration scenario for dispatch, worktree execution, resume, and merge. |

## Safety and human gate

township intentionally performs local git operations only: local worktrees, local branches, local commits, queue files, and local merges into an integration branch. Remote push, GitHub pull request creation, remote merge, production branch updates, and shared default-branch changes require an explicit human gate outside the coordinator loop.

## Install

Copy this project into your Copilot CLI skills folder:

```powershell
New-Item -ItemType Directory -Force $HOME\.copilot\skills\township
Copy-Item -Recurse -Force .\* $HOME\.copilot\skills\township\
```

Then read `SKILL.md` for the coordinator playbook and CLI reference.

## License

MIT
