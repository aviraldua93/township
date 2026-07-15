"""Git worktree helper for township workers."""
from __future__ import annotations

import argparse
import subprocess
from pathlib import Path
from typing import Any


def run_git(repo: str | Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(Path(repo)), *args],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def require_git(repo: str | Path, args: list[str]) -> str:
    completed = run_git(repo, args)
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip() or completed.stdout.strip())
    return completed.stdout


def worktree_path(repo: str | Path, task_id: str) -> Path:
    return Path(repo).resolve() / ".township" / "worktrees" / task_id


def branch_name(task_id: str) -> str:
    return f"worker/{task_id}"


def create_worktree(repo: str | Path, task_id: str, base: str = "main") -> dict[str, str]:
    root = Path(repo).resolve()
    destination = worktree_path(root, task_id)
    branch = branch_name(task_id)
    listed = list_worktrees(root)
    for item in listed:
        if Path(item["path"]).resolve() == destination:
            return {"task_id": task_id, "path": str(destination), "branch": item.get("branch", branch), "status": "exists"}
    destination.parent.mkdir(parents=True, exist_ok=True)
    result = run_git(root, ["worktree", "add", "-b", branch, str(destination), base])
    if result.returncode != 0 and "already exists" in result.stderr:
        result = run_git(root, ["worktree", "add", str(destination), branch])
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or result.stdout.strip())
    return {"task_id": task_id, "path": str(destination), "branch": branch, "status": "created"}


def list_worktrees(repo: str | Path) -> list[dict[str, str]]:
    output = require_git(repo, ["worktree", "list", "--porcelain"])
    items: list[dict[str, str]] = []
    current: dict[str, str] = {}
    for line in output.splitlines():
        if not line:
            if current:
                items.append(current)
                current = {}
            continue
        if line.startswith("worktree "):
            if current:
                items.append(current)
            current = {"path": line.split(" ", 1)[1]}
        elif line.startswith("branch "):
            current["branch"] = line.split(" ", 1)[1].replace("refs/heads/", "")
        elif line.startswith("HEAD "):
            current["head"] = line.split(" ", 1)[1]
    if current:
        items.append(current)
    return items


def remove_worktree(repo: str | Path, task_id: str) -> dict[str, str]:
    root = Path(repo).resolve()
    destination = worktree_path(root, task_id)
    if destination.exists():
        require_git(root, ["worktree", "remove", "--force", str(destination)])
    require_git(root, ["worktree", "prune"])
    return {"task_id": task_id, "path": str(destination), "status": "removed"}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Township git worktree helper")
    parser.add_argument("--repo", type=Path, default=Path.cwd(), help="Target git repository")
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create", help="Create a worker worktree")
    create.add_argument("task_id")
    create.add_argument("--base", default="main")

    sub.add_parser("list", help="List git worktrees")

    remove = sub.add_parser("remove", help="Remove a worker worktree")
    remove.add_argument("task_id")
    return parser


def main(argv: list[str] | None = None) -> int:
    import json

    args = build_parser().parse_args(argv)
    try:
        if args.command == "create":
            print(json.dumps(create_worktree(args.repo, args.task_id, args.base), indent=2, sort_keys=True))
        elif args.command == "list":
            print(json.dumps(list_worktrees(args.repo), indent=2, sort_keys=True))
        elif args.command == "remove":
            print(json.dumps(remove_worktree(args.repo, args.task_id), indent=2, sort_keys=True))
    except RuntimeError as exc:
        print(json.dumps({"error": str(exc)}, indent=2, sort_keys=True))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
