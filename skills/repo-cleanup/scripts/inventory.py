#!/usr/bin/env python3
"""Read-only local Git checkout inventory. Emit one JSON document to stdout."""
import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

SKIP = {".build", ".cache", ".gradle", ".next", ".venv", "DerivedData", "Pods",
        "__pycache__", "node_modules", "target", "vendor", "venv"}


def physical_path(value):
    """Require the caller to select a physical path, including its parents."""
    path = Path(value).expanduser().absolute()
    if not value.strip() or ".." in path.parts:
        raise ValueError("use a nonempty physical path without '..'")
    for part in reversed([path, *path.parents]):
        if part.is_symlink():
            raise ValueError(f"select the physical path explicitly; symlink: {part}")
    return path


def workspace(value):
    try:
        root = physical_path(value)
        if not root.is_dir():
            raise ValueError("root must be a directory")
        return root.resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def git(path, *args, allow=(0,)):
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1",
               GIT_TERMINAL_PROMPT="0")
    # An enclosing Git hook may export paths for an entirely different checkout.
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
                "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
        env.pop(key, None)
    if args[0] != "ls-remote":
        env["GIT_ALLOW_PROTOCOL"] = ""
    result = subprocess.run(["git", "--no-optional-locks", "-c", "core.fsmonitor=false",
                             "-C", str(path), *args], env=env, capture_output=True, timeout=60)
    if result.returncode not in allow:
        raise ValueError(f"git {args[0]} exited {result.returncode}")
    return result.stdout if result.returncode == 0 else b""


def digest(value):
    return hashlib.sha256(os.fsencode(value)).hexdigest()[:20]


def remote_key(url):
    """Conservative grouping hint. No credentials or source URLs in output."""
    if "://" in url:
        parts = urlsplit(url)
        if not parts.hostname or parts.scheme not in ("ssh", "https", "http", "git"):
            return None
        port = parts.port
        default = {"ssh": 22, "https": 443, "http": 80, "git": 9418}[parts.scheme]
        host = parts.hostname.lower() + (f":{port}" if port and port != default else "")
        path = parts.path
    else:
        m = re.fullmatch(r"(?:[^@/:]+@)?([^/:]+):([^?#]+)", url)
        if not m:
            return None
        host, path = m[1].lower(), m[2]
    return digest(host + "/" + path.strip("/").removesuffix(".git"))


def describe(p, base, sizes, bare):
    row = {"path": str(p.relative_to(base)), "kind": "bare" if bare else "checkout"}
    try:
        def value(*args, allow=(0,)):
            return os.fsdecode(git(p, *args, allow=allow)).rstrip("\n")
        if bare:
            if value("rev-parse", "--is-bare-repository") != "true":
                raise ValueError("unverified bare repository marker")
        elif (p / ".git").is_symlink():
            raise ValueError("symlinked Git marker; inspect separately")
        elif Path(value("rev-parse", "--show-toplevel")).resolve() != p:
            raise ValueError("Git marker resolves to a different worktree")
        gd = Path(value("rev-parse", "--absolute-git-dir")).resolve()
        common = Path(value("rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
        row["common_group"] = digest(str(common))
        if gd != common:
            row["kind"] = "linked"
        row["registered_worktrees"] = sum(
            s.startswith(b"worktree ") for s in git(p, "worktree", "list", "--porcelain", "-z").split(b"\0"))
        branch = value("symbolic-ref", "--quiet", "--short", "HEAD", allow=(0, 1))
        head = value("rev-parse", "--verify", "--quiet", "HEAD", allow=(0, 1))
        row.update(branch=branch or None, head=head or None)
        remotes = value("remote").splitlines()
        row["remote_count"] = len(remotes)
        remote = "origin" if "origin" in remotes else remotes[0] if len(remotes) == 1 else None
        row["remote_group_hint"] = remote_key(value("remote", "get-url", remote)) if remote else None
        if not bare:
            # Raw NUL-separated paths may contain newlines. A rename has a second path.
            entries = iter(git(p, "status", "--porcelain=v1", "-z", "--untracked-files=normal",
                               "--ignore-submodules=none").split(b"\0"))
            tracked = untracked = 0
            for ent in entries:
                if not ent:
                    continue
                if ent.startswith(b"?? "):
                    untracked += 1
                else:
                    tracked += 1
                    if set(ent[:2]) & {ord("R"), ord("C")}:
                        next(entries)
            row.update(changed_entries=tracked, untracked_entries=untracked)
        stash = value("reflog", "show", "--format=%H", "refs/stash") if value(
            "rev-parse", "--verify", "--quiet", "refs/stash", allow=(0, 1)) else ""
        row["stashes_in_common_repo"] = len(stash.splitlines())
        row["head_commit_date"] = value("log", "-1", "--format=%cI", "HEAD") if head else None
        last = value("reflog", "show", "-1", "--date=unix", "--format=%gD", "HEAD") if head else ""
        match = re.search(r"@\{(\d+)\}$", last)
        row["head_reflog_epoch"] = int(match[1]) if match else None
        refs = value("for-each-ref", "--count=1", "--format=%(objectname)", "refs/remotes")
        row["commits_outside_cached_remotes"] = int(value(
            "rev-list", "--count", "HEAD", "--branches", "--tags", "--not", "--remotes")) if head and refs else None
        if sizes:
            du = subprocess.run(["du", "-skx", str(p)], capture_output=True, timeout=300)
            if du.returncode:
                raise ValueError("incomplete du measurement")
            row["allocated_kib"] = int(du.stdout.split(None, 1)[0])
    except (OSError, ValueError, subprocess.TimeoutExpired, StopIteration) as e:
        row["inspection_error"] = str(e)
    return row


def scan(root, sizes=False, all_dirs=False):
    rows, errors = [], []
    device = root.stat().st_dev
    def record(e):
        errors.append(str(e))
    for path, dirs, files in os.walk(root, followlinks=False, onerror=record):
        p = Path(path)
        bare = ".git" not in dirs + files and {"HEAD", "config"} <= set(files) and {"objects", "refs"} <= set(dirs)
        if bare or ".git" in dirs or ".git" in files:
            rows.append(describe(p, root, sizes, bare))
        keep = []
        for name in dirs:
            child = p / name
            if bare or name == ".git" or (not all_dirs and name in SKIP):
                continue
            try:
                if not child.is_symlink() and child.stat().st_dev == device:
                    keep.append(name)
            except OSError as e:
                record(e)
        dirs[:] = sorted(keep)
    return {"root": str(root), "skipped_names": [] if all_dirs else sorted(SKIP),
            "walk_errors": errors, "repositories": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("root", type=workspace)
    parser.add_argument("--sizes", action="store_true", help="measure each tree including nested directories")
    parser.add_argument("--all-dirs", action="store_true", help="also discover inside typical generated directories")
    args = parser.parse_args()
    print(json.dumps(scan(args.root, args.sizes, args.all_dirs), indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()
