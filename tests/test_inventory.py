import json
import os
import unittest
from unittest.mock import patch

from support import OfflineCase, git, snapshot


class InventoryTests(OfflineCase):
    def test_inventory_is_read_only_and_keeps_data_local(self):
        self.init_repo()
        git(self.main, "remote", "add", "origin", "https://fixture.invalid/private/example.git")
        git(self.main, "mv", ".gitignore", "renamed\nfile")
        (self.main / "draft").write_text("private contents")
        bare = self.root / "empty.git"
        git(self.root, "init", "-b", "main", "--bare", bare)
        skipped = self.root / "vendor" / "empty"
        git(self.root, "init", "-b", "main", skipped)
        outside = self.temp / "other checkout"
        git(self.temp, "init", "-b", "main", outside)
        (self.root / "alias").symlink_to(outside, target_is_directory=True)
        before = snapshot(self.root), snapshot(outside)
        with patch.dict(os.environ, GIT_DIR=str(outside / ".git"), GIT_WORK_TREE=str(outside)):
            report = self.cli("inventory", self.root, "--sizes").stdout
        self.assertNotIn("fixture.invalid", report)
        self.assertNotIn("private contents", report)
        inventory = json.loads(report)
        self.assertFalse(inventory["walk_errors"])
        rows = {r["path"]: r for r in inventory["repositories"]}
        self.assertEqual(set(rows), {self.main.name, bare.name})
        self.assertEqual(rows[bare.name]["kind"], "bare")
        self.assertIsNone(rows[bare.name]["head"])
        row = rows[self.main.name]
        self.assertEqual((row["changed_entries"], row["untracked_entries"]), (1, 1))
        self.assertGreater(row["allocated_kib"], 0)
        self.assertIsNotNone(row["remote_group_hint"])
        self.assertIsNone(row["commits_outside_cached_remotes"])
        all_dirs = json.loads(self.cli("inventory", self.root, "--all-dirs").stdout)
        self.assertEqual({r["path"] for r in all_dirs["repositories"]},
                         {*rows, str(skipped.relative_to(self.root))})
        self.assertEqual((snapshot(self.root), snapshot(outside)), before)

    def test_bad_git_markers_reported_not_candidates(self):
        self.init_repo()
        linked = self.root / "symlinked marker"
        linked.mkdir()
        (linked / ".git").symlink_to(self.main / ".git", target_is_directory=True)
        broken = self.root / "broken"
        broken.mkdir()
        (broken / ".git").write_text("gitdir: missing\n")
        review = json.loads(self.cli("worktrees", self.root).stdout)
        self.assertEqual({e["path"] for e in review["inspection_errors"]}, {str(linked), str(broken)})
        self.assertEqual(review["groups"], [])

    def test_malformed_and_indirect_roots_rejected_by_all_entry_points(self):
        self.init_repo()
        parent_alias = self.temp / "alias"
        parent_alias.symlink_to(self.root, target_is_directory=True)
        direct = self.temp / "direct"
        direct.symlink_to(self.main, target_is_directory=True)
        before = snapshot(self.root)
        destination = self.temp / "never.tar.gz"
        for path in ("", self.temp / "missing", self.main / ".gitignore",
                     self.main / "..", direct, parent_alias / self.main.name):
            with self.subTest(path=path):
                for script in ("inventory", "worktrees", "archive"):
                    args = [destination] if script == "archive" else []
                    result = self.cli(script, path, *args, ok=False)
                    self.assertIn("argument root" if script != "archive" else "argument repo", result.stderr)
        self.assertFalse(destination.exists())
        self.assertEqual(snapshot(self.root), before)


if __name__ == "__main__":
    unittest.main()
