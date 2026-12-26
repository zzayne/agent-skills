import gzip
import io
import os
import shutil
import stat
import tarfile
import unittest
from unittest.mock import patch

from support import OfflineCase, git, snapshot


class ArchiveTests(OfflineCase):
    def setUp(self):
        super().setUp()
        self.init_repo()
        self.backups = self.temp / "private backups"
        self.backups.mkdir(mode=0o700)
        self.archive = self.backups / "primary copy.tar.gz"

    def archive_cli(self, *flags, ok=True):
        return self.cli("archive", self.main, self.archive, *flags, ok=ok)

    def test_private_round_trip_including_git_and_local_only_files(self):
        (self.main / ".gitignore").write_text("cache/\nnotes/\n")
        git(self.main, "stash", "push", "-m", "local history")
        (self.main / "cache").mkdir()
        (self.main / "cache/unique").write_text("ignored")
        local = self.main / "-run me"
        local.write_text("staged")
        local.chmod(0o755)
        git(self.main, "add", "--", local.name)
        local.write_text("unstaged")
        os.link(local, self.main / "hard link")
        (self.main / ".hidden\nfile").write_text("untracked")
        (self.main / "empty folder").mkdir()
        outside = self.temp / "outside"
        outside.write_text("never copied")
        (self.main / "link").symlink_to(outside)
        before = snapshot(self.main)
        with patch.dict(os.environ, TAR_OPTIONS="--invalid-if-inherited"):
            self.archive_cli()
        self.assertEqual(stat.S_IMODE(self.archive.stat().st_mode), 0o600)
        self.assertIn("Verified", self.archive_cli("--verify").stdout)
        restored = self.temp / "new restore"
        restored.mkdir()
        # Only extract the just-created, verified fixture. Never extract adversarial inputs.
        self.run_command("tar", "-xzpf", self.archive, "-C", restored)
        self.assertEqual(snapshot(restored), before)
        self.assertTrue((restored / "hard link").samefile(restored / local.name))
        git(restored, "fsck", "--full")
        for command in [("rev-parse", "HEAD"), ("for-each-ref",), ("stash", "list", "--format=%H"),
                        ("--no-optional-locks", "status", "--porcelain=v1", "--untracked-files=all")]:
            self.assertEqual(git(restored, *command), git(self.main, *command))
        self.assertEqual(snapshot(self.main), before)
        self.assertEqual(outside.read_text(), "never copied")

    def test_exclusion_is_exact_ignored_and_untracked(self):
        for rel in ("cache", "sub/cache", "tracked/cache", "not ignored"):
            folder = self.main / rel
            folder.mkdir(parents=True)
            (folder / "data").write_text("unique")
        git(self.main, "add", "-f", "tracked/cache/data")
        (self.main / "alias").symlink_to("cache", target_is_directory=True)
        before = snapshot(self.main)
        for bad in ("", ".", "..", "../cache", ".git", "./cache", "cache/", "sub//cache",
                    str(self.main / "cache"), "alias", "not ignored", "tracked/cache", "missing"):
            with self.subTest(bad=bad):
                self.archive_cli("--exclude-dir", bad, ok=False)
                self.assertFalse(self.archive.exists())
        self.archive_cli("--exclude-dir", "cache")
        self.archive_cli("--verify", "--exclude-dir", "cache")
        self.archive_cli("--verify", ok=False)
        with tarfile.open(self.archive) as archive:
            members = {name.removeprefix("./") for name in archive.getnames()}
            self.assertIn("sub/cache/data", members)
            self.assertNotIn("cache/data", members)
        self.assertEqual(before, snapshot(self.main))

    def test_bad_destinations_and_no_overwrite(self):
        self.archive.write_bytes(b"existing")
        alias = self.temp / "linked backups"
        alias.symlink_to(self.backups, target_is_directory=True)
        (self.backups / "link").symlink_to(self.archive)
        (self.backups / "dangling").symlink_to(self.backups / "missing")
        before = snapshot(self.root), snapshot(self.backups)
        for dst in (self.archive, self.main / "nested.tar.gz", self.backups / "link",
                    self.backups / "dangling", alias / "new", self.temp / "missing/new", ""):
            with self.subTest(dst=dst):
                self.cli("archive", self.main, dst, ok=False)
        for flag in ("--delete", "--force", "--apply", "--ver"):
            self.cli("archive", self.main, self.backups / "new", flag, ok=False)
        self.assertEqual(before, (snapshot(self.root), snapshot(self.backups)))

    def test_changes_corruption_and_unexpected_members_fail_closed(self):
        note = self.main / "draft"
        note.write_text("keep")
        note.chmod(0o644)
        self.archive_cli()
        good = self.archive.read_bytes()
        note.write_text("edit")
        self.assertIn("differs", self.archive_cli("--verify", ok=False).stderr)
        self.assertEqual(self.archive.read_bytes(), good)
        note.write_text("keep")
        note.chmod(0o700)
        self.assertIn("mode differs", self.archive_cli("--verify", ok=False).stderr)
        note.chmod(0o644)
        before = snapshot(self.main)
        self.archive.write_bytes(good[:-4])
        self.archive_cli("--verify", ok=False)
        for name in ("./draft", "../escape", "/absolute", "._extra"):
            data = io.BytesIO(gzip.decompress(good))
            with tarfile.open(fileobj=data, mode="a") as tar:
                tar.addfile(tarfile.TarInfo(name))
            self.archive.write_bytes(gzip.compress(data.getvalue()))
            self.assertIn("unexpected", self.archive_cli("--verify", ok=False).stderr)
        self.assertFalse((self.temp / "escape").exists())
        self.assertEqual(snapshot(self.main), before)

    def test_reject_nested_and_shared_git_storage(self):
        nested = self.main / "inner"
        git(self.main, "init", "-b", "main", nested)
        self.assertIn("nested Git", self.archive_cli(ok=False).stderr)
        nested.rename(self.temp / "inner")
        linked = self.temp / "linked checkout"
        git(self.main, "worktree", "add", "-b", "feature", linked)
        before = snapshot(self.main), snapshot(linked)
        self.assertIn("other registered worktrees", self.archive_cli(ok=False).stderr)
        self.assertIn("standalone", self.cli("archive", linked, self.archive, ok=False).stderr)
        self.assertFalse(self.archive.exists())
        self.assertEqual(before, (snapshot(self.main), snapshot(linked)))

    def test_packer_failure_leaves_no_partial_backup(self):
        before = snapshot(self.main)
        broken = self.temp / "broken tools"
        broken.mkdir()
        (broken / "tar").write_text("#!/bin/sh\necho partial\nexit 1\n")
        (broken / "tar").chmod(0o700)
        with patch.dict(os.environ, PATH=str(broken) + os.pathsep + os.environ["PATH"]):
            self.assertIn("tar did not finish", self.archive_cli(ok=False).stderr)
        self.assertEqual(list(self.backups.iterdir()), [])
        self.assertEqual(snapshot(self.main), before)

    def test_source_change_during_packing_prevents_publication(self):
        tools = self.temp / "writer"
        tools.mkdir()
        writer = tools / "tar"
        writer.write_text('#!/bin/sh\n"$TEST_TAR" "$@" || exit 1\necho new > "$NEW_FILE"\n')
        writer.chmod(0o700)
        new = self.main / "late arrival"
        with patch.dict(os.environ, PATH=str(tools) + os.pathsep + os.environ["PATH"],
                        TEST_TAR=shutil.which("tar"), NEW_FILE=str(new)):
            self.assertIn("source changed", self.archive_cli(ok=False).stderr)
        self.assertEqual(new.read_text(), "new\n")
        self.assertEqual(list(self.backups.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
