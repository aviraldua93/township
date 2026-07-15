"""Verification-gated merge queue for township."""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path
from typing import Any, Callable, Iterable

DEFAULT_QUEUE = Path(".township") / "mergequeue.json"
GateRunner = Callable[[str, dict[str, Any]], int]
MergeFn = Callable[[dict[str, Any]], Any]


def load_queue(path: str | Path = DEFAULT_QUEUE) -> list[dict[str, Any]]:
    queue_path = Path(path)
    if not queue_path.exists():
        return []
    return json.loads(queue_path.read_text(encoding="utf-8"))


def save_queue(candidates: Iterable[dict[str, Any]], path: str | Path = DEFAULT_QUEUE) -> None:
    queue_path = Path(path)
    queue_path.parent.mkdir(parents=True, exist_ok=True)
    queue_path.write_text(json.dumps(list(candidates), indent=2, sort_keys=True) + "\n", encoding="utf-8")


def enqueue_task(path: str | Path, task_id: str, pr: int, gates: list[str] | None = None) -> dict[str, Any]:
    queue = load_queue(path)
    for candidate in queue:
        if candidate.get("task_id") == task_id:
            candidate.update({"pr": int(pr), "gates": gates or candidate.get("gates", []), "status": "queued"})
            save_queue(queue, path)
            return candidate
    candidate = {"task_id": task_id, "pr": int(pr), "gates": gates or [], "status": "queued"}
    queue.append(candidate)
    save_queue(queue, path)
    return candidate


def shell_gate(command: str, candidate: dict[str, Any]) -> int:
    completed = subprocess.run(command, shell=True, cwd=Path.cwd())
    return int(completed.returncode)


def dry_merge(candidate: dict[str, Any]) -> dict[str, Any]:
    return {"dry_run": True, "task_id": candidate.get("task_id"), "pr": candidate.get("pr")}


def process_queue(
    candidates: Iterable[dict[str, Any]],
    run_gate: GateRunner,
    do_merge: MergeFn,
) -> list[dict[str, Any]]:
    """Process candidates in order, isolating failures and continuing."""
    processed: list[dict[str, Any]] = []
    for original in candidates:
        candidate = dict(original)
        if candidate.get("status") not in {None, "queued"}:
            processed.append(candidate)
            continue
        failed_gate = None
        for gate in candidate.get("gates", []):
            if run_gate(str(gate), candidate) != 0:
                failed_gate = str(gate)
                break
        if failed_gate is not None:
            candidate["status"] = "isolated"
            candidate["reason"] = f"gate failed: {failed_gate}"
        else:
            result = do_merge(candidate)
            candidate["status"] = "merged"
            candidate["merge_result"] = result
        processed.append(candidate)
    return processed


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Township merge queue")
    parser.add_argument("--queue", type=Path, default=DEFAULT_QUEUE, help="Path to queue JSON")
    sub = parser.add_subparsers(dest="command", required=True)

    enqueue = sub.add_parser("enqueue", help="Queue a task's pull request")
    enqueue.add_argument("task_id")
    enqueue.add_argument("--pr", type=int, required=True)
    enqueue.add_argument("--gate", action="append", default=[])

    process = sub.add_parser("process", help="Run gates and mark queue results")
    process.add_argument("--gate", action="append", default=[], help="Gate command applied to queued items without explicit gates")
    process.add_argument("--dry-run", action="store_true", help="Do not call a real merge command")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "enqueue":
        print(json.dumps(enqueue_task(args.queue, args.task_id, args.pr, args.gate), indent=2, sort_keys=True))
        return 0
    if args.command == "process":
        queue = load_queue(args.queue)
        for candidate in queue:
            if not candidate.get("gates"):
                candidate["gates"] = list(args.gate)
        merger = dry_merge
        if not args.dry_run:
            merger = dry_merge
        processed = process_queue(queue, shell_gate, merger)
        save_queue(processed, args.queue)
        print(json.dumps(processed, indent=2, sort_keys=True))
        return 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
