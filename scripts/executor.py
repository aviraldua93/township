"""Pluggable worker executors for township."""
from __future__ import annotations

import argparse
import json
import subprocess
from pathlib import Path
from typing import Any, Protocol


class Executor(Protocol):
    """Worker executor interface used by the coordinator."""

    def run(self, task: dict[str, Any], worktree_path: str | Path) -> dict[str, Any]:
        """Run one task inside its git worktree and return a JSON-safe result."""


class LocalCommandExecutor:
    """Run task["command"] as a local shell command inside a worktree."""

    def __init__(self, timeout_seconds: int | None = None) -> None:
        self.timeout_seconds = timeout_seconds

    def run(self, task: dict[str, Any], worktree_path: str | Path) -> dict[str, Any]:
        command = str(task.get("command") or "").strip()
        if not command:
            return {
                "status": "failed",
                "exit_code": None,
                "stdout": "",
                "stderr": "task has no command",
                "command": command,
            }
        try:
            completed = subprocess.run(
                command,
                shell=True,
                cwd=Path(worktree_path),
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                timeout=self.timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            return {
                "status": "failed",
                "exit_code": None,
                "stdout": exc.stdout or "",
                "stderr": (exc.stderr or "") + f"\ncommand timed out after {self.timeout_seconds} seconds",
                "command": command,
            }
        return {
            "status": "done" if completed.returncode == 0 else "failed",
            "exit_code": int(completed.returncode),
            "stdout": completed.stdout,
            "stderr": completed.stderr,
            "command": command,
        }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Township local command executor")
    parser.add_argument("--worktree", type=Path, required=True, help="Worker git worktree path")
    parser.add_argument("--command", required=True, help="Shell command to run in the worktree")
    parser.add_argument("--timeout-seconds", type=int)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    result = LocalCommandExecutor(args.timeout_seconds).run({"command": args.command}, args.worktree)
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result["status"] == "done" else 1


if __name__ == "__main__":
    raise SystemExit(main())
