import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

from support import OfflineCase, SCRIPTS, git, snapshot

sys.path.insert(0, str(SCRIPTS))
import worktrees


class WorktreeTests(OfflineCase):
    def setUp(self):
        super().setUp()
        self.init_repo()
        self.remote = self.temp / "local origin.git"
        git(self.temp, "clone", "--bare", "--no-local", self.main, self.remote)
        git(self.main, "remote", "add", "origin", self.remote)
        git(self.main, "update-ref", "refs/remotes/origin/main", "HEAD")
        git(self.main, "remote", "set-head", "origin", "main")
        self.wt = self.root / "feature copy"
        git(self.main, "worktree", "add", "-b", "feature", self.wt)

    def rows(self, live=True, prs=False):
        result = worktrees.review(self.root, live, prs)
        self.assertFalse(result["inspection_errors"])
        self.assertEqual(len(result["groups"]), 1)
        return {Path(r["path"]): r for r in result["groups"][0]["worktrees"]}

    def test_scope_lock_and_live_evidence(self):
        external = self.root.parent / "outside"
        git(self.main, "worktree", "add", "-b", "outside", external)
        offline = self.rows(live=False)
        self.assertEqual(offline[self.wt]["reason"], "cached_ancestor_only")
        self.assertEqual(offline[self.wt]["decision"], "keep")
        rows = self.rows()
        self.assertEqual(rows[self.main]["reason"], "primary_or_bare")
        self.assertEqual(rows[external]["reason"], "outside_root")
        self.assertEqual(rows[self.wt]["decision"], "candidate")
        git(self.main, "worktree", "lock", self.wt)
        self.assertEqual(self.rows()[self.wt]["reason"], "locked")
        git(self.main, "worktree", "unlock", self.wt)
        self.remote.rename(self.remote.with_suffix(".missing"))
        self.assertEqual(self.rows()[self.wt]["reason"], "default_base_unavailable")
        self.assertTrue(self.wt.is_dir())

    def test_ignored_untracked_and_hidden_changes(self):
        cache = self.wt / "cache"
        cache.mkdir()
        (cache / "notes").write_text("unique")
        self.assertEqual(self.rows()[self.wt]["decision"], "keep")
        (cache / "notes").unlink()
        cache.rmdir()
        (self.wt / "draft").write_text("untracked")
        self.assertEqual(self.rows()[self.wt]["decision"], "keep")
        (self.wt / "draft").unlink()
        git(self.wt, "update-index", "--assume-unchanged", ".gitignore")
        (self.wt / ".gitignore").write_text("hidden edit\n")
        self.assertEqual(self.rows()[self.wt]["reason"], "index_hides_working_files")

    def test_reflog_only_commit_and_in_progress(self):
        gd = Path(git(self.wt, "rev-parse", "--absolute-git-dir"))
        (gd / "sequencer").mkdir()
        self.assertEqual(self.rows()[self.wt]["reason"], "operation_in_progress")
        (gd / "sequencer").rmdir()
        git(self.wt, "commit", "--allow-empty", "-m", "abandoned")
        git(self.wt, "reset", "--soft", "HEAD~1")
        self.assertEqual(self.rows()[self.wt]["reason"], "reflog_only_commits")

    def test_squash_merge_requires_exact_head_base_and_landed_merge_commit(self):
        (self.wt / "code").write_text("feature")
        git(self.wt, "add", "code")
        git(self.wt, "commit", "-m", "feature")
        head = git(self.wt, "rev-parse", "HEAD")
        git(self.main, "merge", "--squash", "feature")
        git(self.main, "commit", "-m", "squash")
        tip = git(self.main, "rev-parse", "HEAD")
        git(self.remote, "fetch", self.main, "main:main")
        self.assertEqual(self.rows()[self.wt]["reason"], "merge_unverified")
        pr = {"headRefOid": head, "baseRefName": "main", "mergeCommit": {"oid": tip},
              "url": "https://github.com/example/fixture/pull/7"}
        with patch.object(worktrees, "github_repo", return_value="example/fixture"), \
                patch.object(worktrees, "query_prs", return_value=[pr]):
            self.assertEqual(self.rows(prs=True)[self.wt]["reason"], "exact_head_of_merged_pr")
            pr["mergeCommit"]["oid"] = head
            self.assertEqual(self.rows(prs=True)[self.wt]["decision"], "keep")
            pr["mergeCommit"]["oid"] = tip
            pr["baseRefName"] = "other"
            self.assertEqual(self.rows(prs=True)[self.wt]["decision"], "keep")
            pr["baseRefName"] = "main"
            git(self.wt, "commit", "--allow-empty", "-m", "post-PR work on same branch")
            self.assertEqual(self.rows(prs=True)[self.wt]["decision"], "keep")

    def test_cli_never_acts_on_a_candidate(self):
        before = snapshot(self.root)
        for live in (False, True):
            flags = ["--verify-remote"] if live else []
            result = self.cli("worktrees", self.root, *flags, live=live)
            report = json.loads(result.stdout)
            self.assertFalse(report["inspection_errors"])
            self.assertEqual(report["base_source"], "live" if live else "cached")
            rows = report["groups"][0]["worktrees"]
            self.assertEqual([r["decision"] for r in rows], ["keep", "candidate" if live else "keep"])
            self.assertEqual(snapshot(self.root), before)
        for flag in ("--remove", "--apply", "--force", "--verify", "--github"):
            self.cli("worktrees", self.root, flag, ok=False)
        self.assertEqual(snapshot(self.root), before)

    def test_dirty_index_unmerged_commit_and_stale_approval(self):
        approved = self.rows()[self.wt]
        self.assertEqual(approved["decision"], "candidate")
        (self.wt / ".gitignore").write_text("cache/\ndraft\n")
        for staged in (False, True):
            if staged:
                git(self.wt, "add", ".gitignore")
            self.assertEqual(self.rows()[self.wt]["reason"], "changed_untracked_or_ignored_files")
        git(self.wt, "commit", "-m", "work after review")
        before = snapshot(self.root)
        report = json.loads(self.cli("worktrees", self.root, "--verify-remote", live=True).stdout)
        row = report["groups"][0]["worktrees"][1]
        self.assertNotEqual(row["head"], approved["head"])
        self.assertEqual((row["decision"], row["reason"]), ("keep", "merge_unverified"))
        self.assertEqual(snapshot(self.root), before)

    def test_detached_and_skipped_registrations(self):
        detached = self.root / "detached"
        hidden = self.root / "vendor" / "not scanned"
        git(self.main, "worktree", "add", "--detach", detached)
        git(self.main, "worktree", "add", "-b", "hidden", hidden)
        rows = self.rows()
        self.assertEqual(rows[detached]["reason"], "detached_or_unborn")
        self.assertEqual(rows[hidden]["reason"], "not_scanned")
        self.assertTrue(all(rows[p]["decision"] == "keep" for p in (detached, hidden)))

    def test_manual_nonforced_git_step_preserves_branch(self):
        # Simulate the separate human step only on the exact disposable checkout.
        approved = self.rows()[self.wt]
        self.assertEqual(approved["decision"], "candidate")
        self.assertEqual(self.wt.resolve(strict=True), self.temp / "workspace with spaces/feature copy")
        self.assertEqual(self.rows()[self.wt], approved)
        git(self.main, "worktree", "remove", "--", self.wt)
        self.assertFalse(self.wt.exists())
        self.assertNotIn(str(self.wt), git(self.main, "worktree", "list", "--porcelain"))
        self.assertEqual(git(self.main, "rev-parse", "feature"), approved["head"])

    def test_ssh_alias_resolves_to_the_intended_host(self):
        git(self.main, "remote", "set-url", "origin", "git@personal-host:example/fixture.git")
        for host, expected in (("github.com", "example/fixture"), ("other.example", None)):
            real_run = subprocess.run
            def with_config(cmd, **kwargs):
                if cmd[:2] == ["ssh", "-G"]:
                    return subprocess.CompletedProcess(cmd, 0, stdout="hostname " + host + "\n")
                return real_run(cmd, **kwargs)
            with patch("subprocess.run", side_effect=with_config):
                self.assertEqual(worktrees.github_repo(self.main), expected)


if __name__ == "__main__":
    unittest.main()
