import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "skills/repo-cleanup/scripts"
sys.path.insert(0, str(SCRIPTS))
import worktrees


def git(path, *args):
    return subprocess.run(["git", "-C", str(path), *map(str, args)], check=True,
                          capture_output=True, text=True).stdout.strip()


class WorktreeTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name).resolve()
        env = patch.dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                         GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
                         GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
        env.start()
        self.addCleanup(env.stop)
        self.root = home / "workspace"
        self.main = self.root / "primary"
        self.main.mkdir(parents=True)
        self.remote = home / "origin.git"
        git(home, "init", "--bare", "-b", "main", self.remote)
        git(self.main, "init", "-b", "main")
        (self.main / ".gitignore").write_text("cache/\n")
        git(self.main, "add", ".gitignore")
        git(self.main, "commit", "-m", "base")
        git(self.main, "remote", "add", "origin", self.remote)
        git(self.main, "push", "-u", "origin", "main")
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
        git(self.wt, "reset", "--hard", "HEAD~1")
        self.assertEqual(self.rows()[self.wt]["reason"], "reflog_only_commits")

    def test_squash_merge_requires_exact_head_base_and_landed_merge_commit(self):
        (self.wt / "code").write_text("feature")
        git(self.wt, "add", "code")
        git(self.wt, "commit", "-m", "feature")
        head = git(self.wt, "rev-parse", "HEAD")
        git(self.main, "merge", "--squash", "feature")
        git(self.main, "commit", "-m", "squash")
        tip = git(self.main, "rev-parse", "HEAD")
        git(self.main, "push", "origin", "main")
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

    def test_cli_does_not_update_local_refs(self):
        before = git(self.main, "for-each-ref")
        result = subprocess.run([sys.executable, "-B", str(SCRIPTS / "worktrees.py"),
                                 str(self.root), "--verify-remote"], capture_output=True, check=True)
        self.assertEqual(json.loads(result.stdout)["base_source"], "live")
        self.assertEqual(before, git(self.main, "for-each-ref"))
        self.assertTrue(self.wt.is_dir())
        git(self.main, "worktree", "remove", "--", self.wt)
        self.assertFalse(self.wt.exists())
        self.assertNotIn(str(self.wt), git(self.main, "worktree", "list", "--porcelain"))
        self.assertEqual(git(self.main, "rev-parse", "feature"), git(self.main, "rev-parse", "main"))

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
