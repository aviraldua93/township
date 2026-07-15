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


def main() -> int:
    checks = [("ledger", check_ledger)]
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
