#!/usr/bin/env python3
"""Review registered worktrees. Print JSON; never remove a checkout or update a ref."""
import argparse
import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from inventory import git, scan


def output(repo, *args):
    return os.fsdecode(git(repo, *args)).rstrip("\n")


def registered(repo):
    data = git(repo, "worktree", "list", "--porcelain", "-z")
    for record in data.split(b"\0\0"):
        if record:
            yield dict(os.fsdecode(field).partition(" ")[::2]
                       for field in record.split(b"\0") if field)


def default_base(repo, live):
    if live:
        # Read name and tip from the same advertisement.
        lines = output(repo, "ls-remote", "--symref", "--exit-code", "origin", "HEAD").splitlines()
        name = tip = None
        for line in lines:
            value, _, ref = line.partition("\t")
            if ref == "HEAD" and value.startswith("ref: refs/heads/"):
                name = value[len("ref: refs/heads/"):]
            elif ref == "HEAD" and re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", value):
                tip = value
        if not name or not tip:
            raise ValueError("origin did not advertise a default branch and commit")
        return name, tip
    ref = output(repo, "symbolic-ref", "refs/remotes/origin/HEAD")
    if not ref.startswith("refs/remotes/origin/"):
        raise ValueError("default remote branch unknown")
    return ref[len("refs/remotes/origin/"):], output(repo, "rev-parse", "--verify", ref + "^{commit}")


def github_repo(repo):
    url = output(repo, "remote", "get-url", "origin")
    if "://" in url:
        parsed = urlsplit(url)
        host, path = parsed.hostname or "", parsed.path.strip("/")
        ssh = parsed.scheme == "ssh"
        if parsed.scheme not in ("https", "http", "ssh", "git"):
            return None
    else:
        match = re.fullmatch(r"(?:git@)?([A-Za-z0-9][A-Za-z0-9.-]*):(.+)", url)
        if not match:
            return None
        host, path, ssh = match[1], match[2], True
    if ssh and host != "github.com" and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*", host):
        config = subprocess.run(["ssh", "-G", "git@" + host], check=True, capture_output=True,
                                text=True, timeout=10).stdout.splitlines()
        host = next((line[9:] for line in config if line.startswith("hostname ")), "")
    if host.lower() != "github.com":
        return None
    path = path.removesuffix(".git")
    return path if re.fullmatch(r"[\w.-]+/[\w.-]+", path) else None


def contained(repo, commit, tip):
    return not git(repo, "rev-list", "--max-count=1", commit, "--not", tip)


def query_prs(project, branch, base):
    result = subprocess.run(
        ["gh", "pr", "list", "--repo", "github.com/" + project, "--state", "merged",
         "--head", branch, "--base", base, "--limit", "100", "--json",
         "headRefOid,baseRefName,mergeCommit,url"], env=dict(os.environ, GH_PROMPT_DISABLED="1"),
        capture_output=True, check=True, timeout=30)
    return json.loads(result.stdout)


def merged_pr(repo, branch, head, base, tip):
    project = github_repo(repo)
    if not project:
        return None
    for pr in query_prs(project, branch, base):
        merge = (pr.get("mergeCommit") or {}).get("oid", "")
        if (pr["headRefOid"] == head and pr["baseRefName"] == base
                and re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", merge) and contained(repo, merge, tip)):
            return pr["url"]
    return None


def local_blocker(path, head, branch):
    if output(path, "rev-parse", "--show-toplevel") != str(path):
        return "checkout_mismatch"
    if output(path, "rev-parse", "HEAD") != head or output(path, "symbolic-ref", "HEAD") != branch:
        return "checkout_changed"
    gd = Path(output(path, "rev-parse", "--absolute-git-dir"))
    markers = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "REBASE_HEAD", "BISECT_START",
               "rebase-apply", "rebase-merge", "sequencer")
    if any((gd / marker).exists() for marker in markers):
        return "operation_in_progress"
    common = Path(output(path, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    if (common / "info/grafts").exists() or git(path, "for-each-ref", "--count=1", "refs/replace"):
        return "local_history_overrides"
    if git(path, "status", "--porcelain=v1", "-z", "--untracked-files=all",
           "--ignored=matching", "--ignore-submodules=none"):
        return "changed_untracked_or_ignored_files"
    if any(entry[:1].islower() or entry.startswith(b"S ") for entry in
           git(path, "ls-files", "-v", "-z").split(b"\0")):
        return "index_hides_working_files"
    if any(e.startswith(b"160000 ") for e in git(path, "ls-files", "--stage", "-z").split(b"\0")):
        return "submodules_need_review"
    if git(path, "for-each-ref", "--count=1", "refs/worktree", "refs/bisect", "refs/rewritten"):
        return "worktree_specific_refs"
    if git(path, "rev-list", "--max-count=1", "--single-worktree", "--reflog", "--not", "--all"):
        return "reflog_only_commits"
    return None


def classify(row, entry, path, root, peers, first, repo, base, live, prs):
    if first:
        return "primary_or_bare"
    if not path.is_relative_to(root):
        return "outside_root"
    if "locked" in entry or "prunable" in entry:
        return "locked" if "locked" in entry else "prunable"
    if path not in peers:
        return "not_scanned"
    branch = entry.get("branch", "")
    if not branch.startswith("refs/heads/"):
        return "detached_or_unborn"
    blocker = local_blocker(path, entry["HEAD"], branch)
    if blocker:
        return blocker
    if not base:
        return "default_base_unavailable"
    name, tip = base
    if not live:
        return "cached_ancestor_only" if contained(repo, entry["HEAD"], tip) else "merge_unverified"
    if contained(repo, entry["HEAD"], tip):
        row["decision"] = "candidate"
        return "head_in_live_default_branch"
    if prs:
        url = merged_pr(repo, branch[len("refs/heads/"):], entry["HEAD"], name, tip)
        if url:
            row.update(decision="candidate", pr=url)
            return "exact_head_of_merged_pr"
    return "merge_unverified"


def review(root, live=False, prs=False):
    inventory = scan(root)
    scanned_paths = {root / r["path"]: r for r in inventory["repositories"]}
    result = {"root": str(root), "walk_errors": inventory["walk_errors"], "inspection_errors": [],
              "base_source": "live" if live else "cached", "groups": []}
    groups = {}
    errors = (OSError, ValueError, KeyError, subprocess.SubprocessError)
    for path, repo_row in scanned_paths.items():
        if "inspection_error" in repo_row:
            result["inspection_errors"].append({"path": str(path), "error": repo_row["inspection_error"]})
        if "common_group" in repo_row:
            groups.setdefault(repo_row["common_group"], path)
    for group, repo in groups.items():
        try:
            trees = list(registered(repo))
        except errors:
            result["inspection_errors"].append({"path": str(repo), "error": "worktree_list_failed"})
            continue
        if len(trees) < 2:
            continue
        try:
            base = default_base(repo, live)
        except errors:
            base = None
        record = {"common_group": group, "checkout": str(repo), "base": base, "worktrees": []}
        result["groups"].append(record)
        peers = {p for p, r in scanned_paths.items() if r.get("common_group") == group
                 and "inspection_error" not in r}
        for i, entry in enumerate(trees):
            path = Path(entry["worktree"])
            row = {"path": str(path), "head": entry.get("HEAD"), "branch": entry.get("branch"),
                   "decision": "keep"}
            try:
                row["reason"] = classify(row, entry, path, root, peers,
                                         i == 0, repo, base, live, prs)
            except errors:
                row.update(decision="keep", reason="evidence_unavailable")
            record["worktrees"].append(row)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--verify-remote", action="store_true", help="read origin's advertised default branch")
    parser.add_argument("--github-prs", action="store_true", help="also verify exact merged PRs; implies --verify-remote")
    args = parser.parse_args()
    root = args.root.expanduser().resolve(strict=True)
    if not root.is_dir():
        parser.error("root must be a directory")
    print(json.dumps(review(root, args.verify_remote or args.github_prs, args.github_prs), indent=2))


if __name__ == "__main__":
    main()
