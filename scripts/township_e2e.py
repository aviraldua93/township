"""Offline end-to-end test for the township coordinator."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import ledger
import orchestrator


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def run(command: list[str], cwd: Path, check: bool = True) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(command, cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if check and completed.returncode != 0:
        raise AssertionError(completed.stderr.strip() or completed.stdout.strip())
    return completed


def py_command(code: str) -> str:
    return subprocess.list2cmdline([sys.executable, "-c", code])


def write_file_command(name: str, body: str) -> str:
    code = f"from pathlib import Path; Path({name!r}).write_text({body!r}, encoding='utf-8')"
    return py_command(code)


def git_show(repo: Path, ref: str, file_path: str) -> subprocess.CompletedProcess[str]:
    return run(["git", "show", f"{ref}:{file_path}"], repo, check=False)


def setup_repo(root: Path) -> tuple[Path, Path, dict[str, str]]:
    repo = root / "repo"
    repo.mkdir()
    run(["git", "init"], repo)
    run(["git", "config", "user.email", "township@example.invalid"], repo)
    run(["git", "config", "user.name", "Township Test"], repo)
    (repo / "README.txt").write_text("township e2e\n", encoding="utf-8")
    run(["git", "add", "README.txt"], repo)
    run(["git", "commit", "-m", "init"], repo)
    run(["git", "checkout", "-b", "main"], repo)
    db = repo / ".township" / "ledger.db"
    tasks: dict[str, str] = {}
    fail_gate = py_command("import sys; sys.exit(1)")
    with closing(ledger.connect(db)) as conn:
        stalled = ledger.add_task(conn, "Stalled worker", "old heartbeat", 0, write_file_command("stalled.txt", "stalled\n"))
        tasks["stalled"] = stalled["id"]
        ledger.update_task(conn, stalled["id"], "in_progress", worker="worker-stale")
        old = (datetime.now(timezone.utc) - timedelta(hours=2)).replace(microsecond=0).isoformat()
        conn.execute("UPDATE tasks SET heartbeat_at = ?, updated_at = ? WHERE id = ?", (old, old, stalled["id"]))
        alpha = ledger.add_task(conn, "Write alpha", "success one", 1, write_file_command("alpha.txt", "alpha\n"))
        tasks["alpha"] = alpha["id"]
        isolated = ledger.add_task(conn, "Write isolated", "gate fails", 2, write_file_command("isolated.txt", "isolated\n"), fail_gate)
        tasks["isolated"] = isolated["id"]
        beta = ledger.add_task(conn, "Write beta", "success two", 3, write_file_command("beta.txt", "beta\n"))
        tasks["beta"] = beta["id"]
    return repo, db, tasks


def tasks_by_id(db: Path) -> dict[str, dict]:
    with closing(ledger.connect(db)) as conn:
        return {task["id"]: task for task in ledger.list_tasks(conn)}


def test_run() -> None:
    if shutil.which("git") is None:
        raise AssertionError("git is required")
    with tempfile.TemporaryDirectory(prefix="township-e2e-") as tmp:
        repo, db, task_ids = setup_repo(Path(tmp))
        first = orchestrator.run_town(repo, db, base="main", concurrency=2, stale_minutes=30, max_tasks=2)
        assert_true(first["dispatched"] == 2, "interrupted run should dispatch exactly two tasks")
        assert_true(any(action["task"] == task_ids["stalled"] and action["action"] == "requeue" for action in first["watchdog_actions"]), "stalled task was not requeued")
        after_first = tasks_by_id(db)
        pending_after_first = {task["id"] for task in after_first.values() if task["status"] == "pending"}
        assert_true(task_ids["isolated"] in pending_after_first and task_ids["beta"] in pending_after_first, "interrupted run did not leave expected pending tasks")
        print("PASS resumability setup")

        resumed = orchestrator.run_town(repo, db, base="main", concurrency=2, stale_minutes=30)
        rows = tasks_by_id(db)
        assert_true(rows[task_ids["alpha"]]["status"] == "done", "alpha task not done")
        assert_true(rows[task_ids["stalled"]]["status"] == "done", "stalled task did not complete after requeue")
        assert_true(rows[task_ids["beta"]]["status"] == "done", "beta task not done")
        assert_true(rows[task_ids["isolated"]]["status"] == "isolated", "failing gate task not isolated")
        assert_true(resumed["dispatched"] == 2, "resume did not drain remaining dispatched tasks")
        print("PASS ledger final states")

        for name in ("alpha.txt", "stalled.txt", "beta.txt"):
            shown = git_show(repo, "integration", name)
            assert_true(shown.returncode == 0, f"{name} missing from integration")
        isolated_show = git_show(repo, "integration", "isolated.txt")
        assert_true(isolated_show.returncode != 0, "isolated change was merged into integration")
        print("PASS merge and isolation")

        before_sha = run(["git", "rev-parse", "integration"], repo).stdout.strip()
        queue_path = repo / ".township" / "mergequeue.json"
        before_queue = json.loads(queue_path.read_text(encoding="utf-8"))
        second = orchestrator.run_town(repo, db, base="main", concurrency=2, stale_minutes=30)
        after_sha = run(["git", "rev-parse", "integration"], repo).stdout.strip()
        after_queue = json.loads(queue_path.read_text(encoding="utf-8"))
        assert_true(second["dispatched"] == 0, "idempotent rerun dispatched work")
        assert_true(before_sha == after_sha, "idempotent rerun changed integration")
        assert_true(before_queue == after_queue, "idempotent rerun changed merge queue")
        print("PASS idempotency")


def main() -> int:
    try:
        test_run()
    except Exception as exc:
        print(f"FAIL township_e2e: {exc}")
        return 1
    print("SUMMARY PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
