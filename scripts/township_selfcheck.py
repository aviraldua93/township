"""Self-check for township subsystems."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))


def assert_true(condition: bool, message: str) -> None:
    if not condition:
        raise AssertionError(message)


def check_ledger() -> None:
    import ledger

    with tempfile.TemporaryDirectory(prefix="township-ledger-") as tmp:
        db = Path(tmp) / ".township" / "ledger.db"
        conn = ledger.connect(db)
        try:
            first = ledger.add_task(conn, "Build ledger", "round trip", 1)
            repeat = ledger.add_task(conn, "Build ledger", "round trip", 1)
            other = ledger.add_task(conn, "Build watchdog", "stale tasks", 2)
            assert_true(first["id"] == repeat["id"], "idempotent add returned different id")
            assert_true(first["id"] != other["id"], "distinct tasks must get unique ids")
            assert_true(first["id"].startswith("tw-"), "task id must use tw- prefix")
            claimed = ledger.claim_task(conn, first["id"], "worker-a")
            assert_true(claimed["status"] == "claimed", "claim did not set claimed")
            updated = ledger.update_task(conn, first["id"], "in_progress")
            assert_true(updated["status"] == "in_progress", "update did not persist status")
            rows = ledger.list_tasks(conn, "in_progress")
            assert_true([row["id"] for row in rows] == [first["id"]], "status list mismatch")
        finally:
            conn.close()
        restarted = ledger.connect(db)
        try:
            persisted = ledger.show_task(restarted, first["id"])
            assert_true(persisted["status"] == "in_progress", "state did not persist after reopen")
        finally:
            restarted.close()


def check_watchdog() -> None:
    import watchdog
    from datetime import datetime, timedelta, timezone

    now = datetime(2026, 7, 15, 20, 0, tzinfo=timezone.utc)
    stale = (now - timedelta(hours=2)).isoformat()
    fresh = (now - timedelta(minutes=5)).isoformat()
    actions = watchdog.patrol(
        [
            {"id": "tw-stale", "status": "in_progress", "worker": "worker-a", "heartbeat_at": stale},
            {"id": "tw-fresh", "status": "in_progress", "worker": "worker-b", "heartbeat_at": fresh},
            {"id": "tw-done", "status": "done", "worker": "worker-c", "heartbeat_at": stale},
        ],
        now=now,
        stale_after=timedelta(minutes=30),
    )
    assert_true(len(actions) == 1, "watchdog should return exactly one stale action")
    assert_true(actions[0]["task"] == "tw-stale", "watchdog flagged wrong task")
    assert_true(actions[0]["action"] in {"requeue", "escalate"}, "watchdog action must be recoverable")


def check_mergequeue() -> None:
    import mergequeue

    calls: list[tuple[str, str]] = []
    merged: list[str] = []

    def fake_gate(gate: str, candidate: dict) -> int:
        calls.append((candidate["task_id"], gate))
        return 1 if gate == "fail" else 0

    def fake_merge(candidate: dict) -> dict:
        merged.append(candidate["task_id"])
        return {"merged": candidate["task_id"]}

    candidates = [
        {"task_id": "tw-pass", "pr": 1, "gates": ["ok", "ok2"], "status": "queued"},
        {"task_id": "tw-fail", "pr": 2, "gates": ["ok", "fail", "never"], "status": "queued"},
        {"task_id": "tw-pass2", "pr": 3, "gates": [], "status": "queued"},
    ]
    processed = mergequeue.process_queue(candidates, fake_gate, fake_merge)
    assert_true([item["task_id"] for item in processed] == ["tw-pass", "tw-fail", "tw-pass2"], "queue order changed")
    assert_true(processed[0]["status"] == "merged", "passing candidate was not merged")
    assert_true(processed[1]["status"] == "isolated", "failing candidate was not isolated")
    assert_true(processed[2]["status"] == "merged", "queue did not continue after isolation")
    assert_true(merged == ["tw-pass", "tw-pass2"], "merge calls mismatch")
    assert_true(("tw-fail", "never") not in calls, "failed candidate should stop at failing gate")


def check_worktree() -> None:
    import worktree

    if shutil.which("git") is None:
        print("SKIP worktree: git unavailable")
        return
    probe = subprocess.run(["git", "worktree", "list"], text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if probe.returncode != 0 and "worktree" in probe.stderr.lower() and "not a git command" in probe.stderr.lower():
        print("SKIP worktree: git worktree unsupported")
        return
    with tempfile.TemporaryDirectory(prefix="township-worktree-") as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=repo, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        subprocess.run(["git", "config", "user.email", "selfcheck@example.invalid"], cwd=repo, check=True)
        subprocess.run(["git", "config", "user.name", "Self Check"], cwd=repo, check=True)
        (repo / "README.txt").write_text("selfcheck\n", encoding="utf-8")
        subprocess.run(["git", "add", "README.txt"], cwd=repo, check=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        created = worktree.create_worktree(repo, "tw-work", base="HEAD")
        path = Path(created["path"])
        assert_true(path.exists(), "worktree directory was not created")
        listed = worktree.list_worktrees(repo)
        assert_true(any(Path(item["path"]).resolve() == path.resolve() for item in listed), "worktree list did not include created tree")
        metadata = repo / ".git" / "worktrees"
        assert_true(metadata.exists() and any(metadata.iterdir()), "git worktree metadata missing")
        worktree.remove_worktree(repo, "tw-work")
        assert_true(not path.exists(), "worktree directory was not removed")
        remaining_metadata = list(metadata.iterdir()) if metadata.exists() else []
        assert_true(not remaining_metadata, "git worktree metadata was not pruned")


def main() -> int:
    checks = [("ledger", check_ledger), ("watchdog", check_watchdog), ("mergequeue", check_mergequeue), ("worktree", check_worktree)]
    failures: list[tuple[str, str]] = []
    for name, check in checks:
        try:
            check()
            print(f"PASS {name}")
        except Exception as exc:
            failures.append((name, str(exc)))
            print(f"FAIL {name}: {exc}")
    if failures:
        print("SUMMARY FAIL")
        return 1
    print("SUMMARY PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
