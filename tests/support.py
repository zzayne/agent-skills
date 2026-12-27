"""Offline CLI fixtures. All checkouts, homes and archive destinations are disposable."""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "skills/repo-cleanup/scripts"


def git(path, *args):
    return subprocess.run(["git", "-C", str(path), *map(str, args)], check=True,
                          capture_output=True, text=True, timeout=30).stdout.strip()


def snapshot(root):
    """Include Git admin files, ignored files, empty directories and link targets."""
    result = {}
    for path in root.rglob("*"):
        data = None
        if path.is_symlink():
            data = os.readlink(path)
        elif path.is_file():
            data = hashlib.sha256(path.read_bytes()).digest()
        result[path.relative_to(root)] = path.lstat().st_mode, data
    return result


class OfflineCase(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="skill tests ")
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name).resolve()
        self.home = self.temp / "test home"
        self.home.mkdir()
        env = patch.dict(os.environ, {
            "HOME": str(self.home), "USERPROFILE": str(self.home),
            "XDG_CONFIG_HOME": str(self.home / ".config"),
            "PATH": os.environ["PATH"], "LC_ALL": "C",
            "TMPDIR": str(self.temp), "TEMP": str(self.temp), "TMP": str(self.temp),
            "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
            # Git may otherwise start asynchronous maintenance after a fixture commit.
            # Keep byte-for-byte snapshots deterministic without ignoring any Git files.
            "GIT_CONFIG_COUNT": "2",
            "GIT_CONFIG_KEY_0": "maintenance.auto", "GIT_CONFIG_VALUE_0": "false",
            "GIT_CONFIG_KEY_1": "gc.auto", "GIT_CONFIG_VALUE_1": "0",
            "GIT_ATTR_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
            "GIT_ALLOW_PROTOCOL": "file", "GIT_NO_LAZY_FETCH": "1",
            "GIT_AUTHOR_NAME": "Fixture", "GIT_COMMITTER_NAME": "Fixture",
            "GIT_AUTHOR_EMAIL": "test@example.invalid", "GIT_COMMITTER_EMAIL": "test@example.invalid",
            "GIT_AUTHOR_DATE": "2025-01-01T00:00:00Z", "GIT_COMMITTER_DATE": "2025-01-01T00:00:00Z",
        }, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.root = self.temp / "workspace with spaces"
        self.root.mkdir()
        self.main = self.root / "primary clone"
        self.config = self.home / ".codex"

    def install(self, name, config=None):
        folder = (config or self.config) / "skills" / name
        return shutil.copytree(ROOT / "skills" / name, folder, symlinks=True)

    def init_repo(self):
        git(self.root, "init", "-b", "main", self.main)
        (self.main / ".gitignore").write_text("cache/\n")
        git(self.main, "add", ".gitignore")
        git(self.main, "commit", "-m", "base")

    def run_command(self, *args, cwd=None, ok=True, env=None):
        result = subprocess.run(args, cwd=cwd or self.temp, env=env,
                                text=True, capture_output=True, timeout=60)
        self.assertIn(result.returncode, (0,) if ok else (1, 2), (args, result.stdout, result.stderr))
        if not ok:
            self.assertTrue(result.stderr.strip(), "expected an actionable diagnostic")
        self.assertNotIn("Traceback", result.stderr)
        return result

    def cli(self, script, *args, ok=True, live=False):
        """Run the installed entry point. Refuse mutations even if a failure is swallowed."""
        package = self.config / "skills/repo-cleanup"
        if not package.exists():
            self.install("repo-cleanup")
        guard = self.temp / "tools"
        guard.mkdir(exist_ok=True)
        blocked = guard / "blocked"
        wrapper = guard / "git"
        if not wrapper.exists():
            shutil.copyfile(ROOT / "tests/read-only-git.sh", wrapper)
            wrapper.chmod(0o700)
            for tool in ("gh", "ssh", "rm"):
                (guard / tool).symlink_to(wrapper)
        env = dict(os.environ, PATH=str(guard) + os.pathsep + os.environ["PATH"],
                   REAL_GIT=shutil.which("git"), BLOCKED=str(blocked), LIVE="yes" if live else "no")
        result = self.run_command(sys.executable, "-B", "scripts/" + script + ".py",
                                  *args, cwd=package, env=env, ok=ok)
        if blocked.exists():
            self.fail("unexpected command: " + blocked.read_text())
        return result
