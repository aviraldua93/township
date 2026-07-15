"""Stall detection for township workers."""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable

import ledger


def parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    text = value.replace("Z", "+00:00")
    parsed = datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def patrol(
    tasks: Iterable[dict[str, Any]],
    now: datetime | None = None,
    stale_after: timedelta = timedelta(minutes=30),
) -> list[dict[str, str]]:
    """Return recovery actions for stale in-progress tasks."""
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    actions: list[dict[str, str]] = []
    for task in tasks:
        if task.get("status") != "in_progress":
            continue
        last_seen = parse_time(task.get("heartbeat_at") or task.get("updated_at"))
        if last_seen is None:
            actions.append(
                {
                    "task": str(task.get("id")),
                    "worker": str(task.get("worker") or ""),
                    "action": "escalate",
                    "reason": "in_progress task has no heartbeat or update timestamp",
                }
            )
            continue
        age = current - last_seen
        if age > stale_after:
            action = "requeue" if task.get("worker") else "escalate"
            actions.append(
                {
                    "task": str(task.get("id")),
                    "worker": str(task.get("worker") or ""),
                    "action": action,
                    "reason": f"in_progress task stale for {int(age.total_seconds())} seconds",
                }
            )
    return actions


def patrol_ledger(db_path: str | Path, stale_minutes: int = 30) -> list[dict[str, str]]:
    conn = ledger.connect(db_path)
    try:
        return patrol(ledger.list_tasks(conn), stale_after=timedelta(minutes=stale_minutes))
    finally:
        conn.close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Township watchdog")
    parser.add_argument("--db", type=Path, default=ledger.default_db_path(), help="Path to ledger.db")
    sub = parser.add_subparsers(dest="command", required=True)
    patrol_cmd = sub.add_parser("patrol", help="Find stale in-progress tasks")
    patrol_cmd.add_argument("--stale-minutes", type=int, default=30)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "patrol":
        print(json.dumps(patrol_ledger(args.db, args.stale_minutes), indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
