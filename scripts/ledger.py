"""Git-backed SQLite work ledger for township."""
from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

STATUSES = {"pending", "claimed", "in_progress", "blocked", "done", "isolated"}
DEFAULT_DB = Path(".township") / "ledger.db"


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def default_db_path(workspace: str | Path | None = None) -> Path:
    root = Path(workspace) if workspace is not None else Path.cwd()
    return root / DEFAULT_DB


def make_task_id(title: str, description: str = "", existing: Iterable[str] = ()) -> str:
    seed = f"{title.strip()}\n{description.strip()}".encode("utf-8")
    digest = hashlib.sha1(seed).hexdigest()
    existing_set = set(existing)
    for size in range(6, len(digest) + 1):
        candidate = f"tw-{digest[:size]}"
        if candidate not in existing_set:
            return candidate
    raise RuntimeError("could not create unique task id")


def connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(db_path) if db_path is not None else default_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    init_db(conn)
    return conn


def _create_tasks_table(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS tasks (
            id TEXT PRIMARY KEY,
            title TEXT NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            priority INTEGER NOT NULL DEFAULT 3,
            status TEXT NOT NULL CHECK(status IN ('pending','claimed','in_progress','blocked','done','isolated')),
            worker TEXT,
            command TEXT,
            gate TEXT,
            result_json TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            heartbeat_at TEXT
        )
        """
    )


def init_db(conn: sqlite3.Connection) -> None:
    existing = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'tasks'").fetchone()
    if existing and "isolated" not in (existing["sql"] or ""):
        conn.execute("ALTER TABLE tasks RENAME TO tasks_old")
        _create_tasks_table(conn)
        conn.execute(
            """
            INSERT INTO tasks(id, title, description, priority, status, worker, created_at, updated_at, heartbeat_at)
            SELECT id, title, description, priority, status, worker, created_at, updated_at, heartbeat_at
            FROM tasks_old
            """
        )
        conn.execute("DROP TABLE tasks_old")
    else:
        _create_tasks_table(conn)
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(tasks)").fetchall()}
    for name in ("command", "gate", "result_json"):
        if name not in columns:
            conn.execute(f"ALTER TABLE tasks ADD COLUMN {name} TEXT")
    conn.commit()


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def add_task(
    conn: sqlite3.Connection,
    title: str,
    description: str = "",
    priority: int = 3,
    command: str | None = None,
    gate: str | None = None,
) -> dict[str, Any]:
    existing = conn.execute("SELECT id FROM tasks").fetchall()
    task_id = make_task_id(title, description, (row["id"] for row in existing))
    duplicate = conn.execute(
        "SELECT * FROM tasks WHERE title = ? AND description = ?", (title, description)
    ).fetchone()
    if duplicate:
        if command is not None or gate is not None:
            conn.execute(
                "UPDATE tasks SET command = COALESCE(?, command), gate = COALESCE(?, gate) WHERE id = ?",
                (command, gate, duplicate["id"]),
            )
            conn.commit()
            return show_task(conn, duplicate["id"])
        return dict(duplicate)
    now = utc_now()
    conn.execute(
        """
        INSERT INTO tasks(id, title, description, priority, status, command, gate, created_at, updated_at)
        VALUES (?, ?, ?, ?, 'pending', ?, ?, ?, ?)
        """,
        (task_id, title, description, int(priority), command, gate, now, now),
    )
    conn.commit()
    return show_task(conn, task_id)


def show_task(conn: sqlite3.Connection, task_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
    if row is None:
        raise KeyError(f"task not found: {task_id}")
    return dict(row)


def list_tasks(conn: sqlite3.Connection, status: str | None = None) -> list[dict[str, Any]]:
    if status:
        if status not in STATUSES:
            raise ValueError(f"invalid status: {status}")
        rows = conn.execute(
            "SELECT * FROM tasks WHERE status = ? ORDER BY priority ASC, id ASC", (status,)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM tasks ORDER BY priority ASC, id ASC").fetchall()
    return [dict(row) for row in rows]


def claim_task(conn: sqlite3.Connection, task_id: str, worker: str) -> dict[str, Any]:
    task = show_task(conn, task_id)
    if task["status"] not in {"pending", "claimed"}:
        raise ValueError(f"cannot claim task in status {task['status']}")
    if task["worker"] not in (None, worker):
        raise ValueError(f"task already claimed by {task['worker']}")
    now = utc_now()
    conn.execute(
        "UPDATE tasks SET status = 'claimed', worker = ?, updated_at = ?, heartbeat_at = ? WHERE id = ?",
        (worker, now, now, task_id),
    )
    conn.commit()
    return show_task(conn, task_id)


def update_task(
    conn: sqlite3.Connection,
    task_id: str,
    status: str | None = None,
    worker: str | None = None,
    heartbeat: bool = True,
    result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if status is not None and status not in STATUSES:
        raise ValueError(f"invalid status: {status}")
    show_task(conn, task_id)
    now = utc_now()
    fields = ["updated_at = ?"]
    values: list[Any] = [now]
    if status is not None:
        fields.append("status = ?")
        values.append(status)
    if worker is not None:
        fields.append("worker = ?")
        values.append(worker)
    if heartbeat:
        fields.append("heartbeat_at = ?")
        values.append(now)
    if result is not None:
        fields.append("result_json = ?")
        values.append(json.dumps(result, sort_keys=True))
    values.append(task_id)
    conn.execute(f"UPDATE tasks SET {', '.join(fields)} WHERE id = ?", values)
    conn.commit()
    return show_task(conn, task_id)


def requeue_task(conn: sqlite3.Connection, task_id: str, clear_worker: bool = True) -> dict[str, Any]:
    show_task(conn, task_id)
    now = utc_now()
    if clear_worker:
        conn.execute(
            "UPDATE tasks SET status = 'pending', worker = NULL, updated_at = ?, heartbeat_at = NULL WHERE id = ?",
            (now, task_id),
        )
    else:
        conn.execute(
            "UPDATE tasks SET status = 'pending', updated_at = ?, heartbeat_at = NULL WHERE id = ?",
            (now, task_id),
        )
    conn.commit()
    return show_task(conn, task_id)


def assign_task(conn: sqlite3.Connection, worker: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT id FROM tasks WHERE status = 'pending' ORDER BY priority ASC, id ASC LIMIT 1"
    ).fetchone()
    if row is None:
        return None
    return claim_task(conn, row["id"], worker)


def print_json(value: Any) -> None:
    print(json.dumps(value, indent=2, sort_keys=True))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Township work ledger")
    parser.add_argument("--db", type=Path, default=None, help="Path to ledger.db")
    sub = parser.add_subparsers(dest="command", required=True)

    add = sub.add_parser("add", help="Add a task idempotently")
    add.add_argument("--title", required=True)
    add.add_argument("--desc", default="")
    add.add_argument("--priority", type=int, default=3)
    add.add_argument("--command")
    add.add_argument("--gate")

    claim = sub.add_parser("claim", help="Claim a task for a worker")
    claim.add_argument("id")
    claim.add_argument("--worker", required=True)

    update = sub.add_parser("update", help="Update task status")
    update.add_argument("id")
    update.add_argument("--status", required=True, choices=sorted(STATUSES))
    update.add_argument("--worker")

    list_cmd = sub.add_parser("list", help="List tasks")
    list_cmd.add_argument("--status", choices=sorted(STATUSES))

    show = sub.add_parser("show", help="Show one task")
    show.add_argument("id")

    assign = sub.add_parser("assign", help="Assign next pending task")
    assign.add_argument("--worker", required=True)

    requeue = sub.add_parser("requeue", help="Move a task back to pending")
    requeue.add_argument("id")
    requeue.add_argument("--keep-worker", action="store_true")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    with connect(args.db) as conn:
        try:
            if args.command == "add":
                print_json(add_task(conn, args.title, args.desc, args.priority, args.command, args.gate))
            elif args.command == "claim":
                print_json(claim_task(conn, args.id, args.worker))
            elif args.command == "update":
                print_json(update_task(conn, args.id, args.status, args.worker))
            elif args.command == "list":
                print_json(list_tasks(conn, args.status))
            elif args.command == "show":
                print_json(show_task(conn, args.id))
            elif args.command == "assign":
                print_json(assign_task(conn, args.worker))
            elif args.command == "requeue":
                print_json(requeue_task(conn, args.id, not args.keep_worker))
        except (KeyError, ValueError) as exc:
            print_json({"error": str(exc)})
            return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
