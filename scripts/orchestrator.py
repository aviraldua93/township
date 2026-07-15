"""Township coordinator loop."""
from __future__ import annotations

import argparse
import json
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import closing
from pathlib import Path
from typing import Any

import executor as executor_mod
import ledger
import mergequeue
import watchdog
import worktree


def run_git(repo: str | Path, args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        ["git", "-C", str(Path(repo)), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if check and completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or completed.stdout.strip())
    return completed


def current_branch(repo: str | Path) -> str:
    result = run_git(repo, ["branch", "--show-current"])
    branch = result.stdout.strip()
    return branch or "HEAD"


def branch_exists(repo: str | Path, branch: str) -> bool:
    return run_git(repo, ["rev-parse", "--verify", branch], check=False).returncode == 0


def ensure_integration_branch(repo: str | Path, integration_branch: str, base: str) -> None:
    if branch_exists(repo, integration_branch):
        run_git(repo, ["checkout", integration_branch])
    else:
        run_git(repo, ["checkout", "-b", integration_branch, base])


def commit_worker_changes(worktree_path: str | Path, task: dict[str, Any]) -> dict[str, Any]:
    path = Path(worktree_path)
    run_git(path, ["add", "-A"])
    diff = run_git(path, ["diff", "--cached", "--quiet"], check=False)
    if diff.returncode == 0:
        return {"committed": False, "reason": "no changes"}
    message = f"Complete {task['id']}"
    run_git(path, ["commit", "-m", message])
    sha = run_git(path, ["rev-parse", "HEAD"]).stdout.strip()
    return {"committed": True, "commit": sha}


def local_merge(repo: str | Path, candidate: dict[str, Any], integration_branch: str, base: str) -> dict[str, Any]:
    ensure_integration_branch(repo, integration_branch, base)
    branch = str(candidate["branch"])
    before = run_git(repo, ["rev-parse", "HEAD"]).stdout.strip()
    merge = run_git(repo, ["merge", "--no-ff", "--no-edit", branch], check=False)
    if merge.returncode != 0:
        run_git(repo, ["merge", "--abort"], check=False)
        raise RuntimeError(merge.stderr.strip() or merge.stdout.strip())
    after = run_git(repo, ["rev-parse", "HEAD"]).stdout.strip()
    return {"branch": branch, "before": before, "after": after, "merged": before != after}


def gate_runner(repo: str | Path, command: str, candidate: dict[str, Any]) -> int:
    completed = subprocess.run(command, shell=True, cwd=Path(repo))
    return int(completed.returncode)


def _task_gates(task: dict[str, Any]) -> list[str]:
    gate = task.get("gate")
    if not gate:
        return []
    text = str(gate).strip()
    if not text:
        return []
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        return [text]
    if isinstance(parsed, list):
        return [str(item) for item in parsed]
    return [str(parsed)]


def _run_one(
    repo: Path,
    db_path: Path,
    task: dict[str, Any],
    base: str,
    worker_executor: executor_mod.Executor,
) -> dict[str, Any]:
    task_id = str(task["id"])
    worker = f"worker-{task_id}"
    with closing(ledger.connect(db_path)) as conn:
        ledger.claim_task(conn, task_id, worker)
        ledger.update_task(conn, task_id, "in_progress", worker=worker)
    created = worktree.create_worktree(repo, task_id, base=base)
    task = dict(task)
    task["worktree_path"] = created["path"]
    task["branch"] = created["branch"]
    result = worker_executor.run(task, created["path"])
    with closing(ledger.connect(db_path)) as conn:
        ledger.update_task(conn, task_id, "in_progress", worker=worker, result=result)
    if result.get("status") != "done":
        with closing(ledger.connect(db_path)) as conn:
            ledger.update_task(conn, task_id, "blocked", worker=worker, result=result)
        return {"task_id": task_id, "status": "blocked", "result": result}
    commit_result = commit_worker_changes(created["path"], task)
    with closing(ledger.connect(db_path)) as conn:
        ledger.update_task(conn, task_id, "done", worker=worker, result={"executor": result, "commit": commit_result})
    return {
        "task_id": task_id,
        "status": "done",
        "branch": created["branch"],
        "gates": _task_gates(task),
        "commit": commit_result,
    }


def _apply_watchdog(db_path: Path, stale_minutes: int) -> list[dict[str, str]]:
    with closing(ledger.connect(db_path)) as conn:
        tasks = ledger.list_tasks(conn)
        actions = watchdog.patrol(tasks, stale_after=watchdog.timedelta(minutes=stale_minutes))
        for action in actions:
            if action.get("action") == "requeue":
                ledger.requeue_task(conn, action["task"])
            elif action.get("action") == "escalate":
                ledger.update_task(conn, action["task"], "blocked", heartbeat=False)
    return actions


def _process_merges(
    repo: Path,
    queue_path: Path,
    db_path: Path,
    integration_branch: str,
    base: str,
    completed: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    queue = mergequeue.load_queue(queue_path)
    known = {item.get("task_id") for item in queue}
    for item in completed:
        if item.get("status") != "done" or item.get("task_id") in known:
            continue
        queue.append(
            {
                "task_id": item["task_id"],
                "branch": item["branch"],
                "gates": item.get("gates", []),
                "status": "queued",
            }
        )
    processed = mergequeue.process_queue(
        queue,
        lambda gate, candidate: gate_runner(repo, gate, candidate),
        lambda candidate: local_merge(repo, candidate, integration_branch, base),
    )
    mergequeue.save_queue(processed, queue_path)
    with closing(ledger.connect(db_path)) as conn:
        for candidate in processed:
            if candidate.get("status") == "isolated":
                task = ledger.show_task(conn, candidate["task_id"])
                if task["status"] != "isolated":
                    ledger.update_task(conn, candidate["task_id"], "isolated", result=candidate)
            elif candidate.get("status") == "merged":
                task = ledger.show_task(conn, candidate["task_id"])
                if task["status"] != "done":
                    ledger.update_task(conn, candidate["task_id"], "done", result=candidate)
    return processed


def _actionable(conn: Any) -> list[dict[str, Any]]:
    return [task for task in ledger.list_tasks(conn) if task["status"] in {"pending", "in_progress", "claimed"}]


def run_town(
    repo_path: str | Path,
    ledger_path: str | Path | None = None,
    queue_path: str | Path | None = None,
    base: str | None = None,
    integration_branch: str = "integration",
    concurrency: int = 1,
    stale_minutes: int = 30,
    executor: executor_mod.Executor | None = None,
    max_cycles: int | None = None,
    max_tasks: int | None = None,
) -> dict[str, Any]:
    repo = Path(repo_path).resolve()
    db_path = Path(ledger_path).resolve() if ledger_path is not None else ledger.default_db_path(repo).resolve()
    q_path = Path(queue_path).resolve() if queue_path is not None else (repo / ".township" / "mergequeue.json").resolve()
    worker_executor = executor or executor_mod.LocalCommandExecutor()
    base_ref = base or current_branch(repo)
    cycles = 0
    dispatched = 0
    all_watchdog_actions: list[dict[str, str]] = []
    all_completed: list[dict[str, Any]] = []
    last_queue: list[dict[str, Any]] = mergequeue.load_queue(q_path)
    while True:
        cycles += 1
        all_watchdog_actions.extend(_apply_watchdog(db_path, stale_minutes))
        with closing(ledger.connect(db_path)) as conn:
            pending = ledger.list_tasks(conn, "pending")
            actionable = _actionable(conn)
        if not pending:
            last_queue = _process_merges(repo, q_path, db_path, integration_branch, base_ref, [])
            with closing(ledger.connect(db_path)) as conn:
                actionable = _actionable(conn)
            if not actionable:
                break
        remaining_budget = None if max_tasks is None else max_tasks - dispatched
        if remaining_budget is not None and remaining_budget <= 0:
            break
        batch_size = max(1, int(concurrency))
        if remaining_budget is not None:
            batch_size = min(batch_size, remaining_budget)
        batch = pending[:batch_size]
        if not batch:
            if max_cycles is not None and cycles >= max_cycles:
                break
            continue
        completed: list[dict[str, Any]] = []
        with ThreadPoolExecutor(max_workers=batch_size) as pool:
            futures = [pool.submit(_run_one, repo, db_path, task, base_ref, worker_executor) for task in batch]
            for future in as_completed(futures):
                completed.append(future.result())
        dispatched += len(batch)
        all_completed.extend(completed)
        last_queue = _process_merges(repo, q_path, db_path, integration_branch, base_ref, completed)
        if max_cycles is not None and cycles >= max_cycles:
            break
    with closing(ledger.connect(db_path)) as conn:
        final_tasks = ledger.list_tasks(conn)
    return {
        "cycles": cycles,
        "dispatched": dispatched,
        "watchdog_actions": all_watchdog_actions,
        "completed": all_completed,
        "queue": last_queue,
        "tasks": final_tasks,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run the township coordinator loop")
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="Target git repository")
    parser.add_argument("--db", type=Path, help="Ledger database path")
    parser.add_argument("--queue", type=Path, help="Merge queue JSON path")
    parser.add_argument("--base", help="Base ref for worker and integration branches")
    parser.add_argument("--integration", default="integration", help="Local integration branch")
    parser.add_argument("--concurrency", type=int, default=1)
    parser.add_argument("--stale-minutes", type=int, default=30)
    parser.add_argument("--max-cycles", type=int)
    parser.add_argument("--max-tasks", type=int)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    summary = run_town(
        args.repo,
        ledger_path=args.db,
        queue_path=args.queue,
        base=args.base,
        integration_branch=args.integration,
        concurrency=args.concurrency,
        stale_minutes=args.stale_minutes,
        max_cycles=args.max_cycles,
        max_tasks=args.max_tasks,
    )
    print(json.dumps(summary, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
