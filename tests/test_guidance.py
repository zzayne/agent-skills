"""Check the human approval boundary and the commands shipped to skill users."""
import json
import re
import shutil
import sys
import unittest

from support import OfflineCase, ROOT


class GuidanceTests(OfflineCase):
    def test_only_manual_removal_is_after_approval_and_recheck(self):
        package = ROOT / "skills/repo-cleanup"
        guide = (package / "SKILL.md").read_text()
        worktrees = (package / "references/worktrees.md").read_text()
        archive = (package / "references/archive.md").read_text()
        for page in (guide, worktrees, archive):
            self.assertIn("**Approval required.**", page)
        self.assertIn("exact paths and actions", guide)
        self.assertIn("keep the source", archive)
        self.assertLess(archive.index("**Approval required.**"), archive.index("scripts/archive.py"))
        remove = 'git -C "$primary" worktree remove -- "$approved_worktree"'
        before, after = worktrees.split(remove)
        self.assertIn("rerun the live check", before)
        self.assertIn("**Approval required.**", before)
        self.assertIn('git -C "$primary" worktree list --porcelain', after)
        commands = self.shell_blocks()
        self.assertEqual(commands.count(remove), 1)
        self.assertNotRegex(commands.replace(remove, ""), r"\b(rm|rmdir|remove|prune|clean|reset|push)\b"
                                                        r"|--force\b|\bbranch\s+-[dD]")

    @staticmethod
    def shell_blocks():
        blocks = []
        for path in (ROOT / "skills").rglob("*.md"):
            blocks.extend(re.findall(r"(?:~~~|```)(?:sh|bash)\n(.*?)(?:~~~|```)", path.read_text(), re.S))
        return "\n".join(blocks)

    def test_shell_examples_parse_and_quoted_entry_point_runs(self):
        package = self.install("repo-cleanup")
        # Parse the guides only. Never execute arbitrary Markdown or its removal example.
        command = 'cd "$1" && "$2" -B scripts/inventory.py "$3" --sizes'
        for name in ("sh", "bash", "zsh"):
            shell = shutil.which(name)
            if not shell:
                continue
            with self.subTest(shell=shell):
                self.run_command(shell, "-n", "-c", self.shell_blocks())
                output = self.run_command(shell, "-c", command, name, package, sys.executable, self.root)
                self.assertEqual(json.loads(output.stdout)["root"], str(self.root))

    def test_ui_criteria_and_unavailable_path(self):
        skill = self.install("ui-acceptance")
        guide = (skill / "SKILL.md").read_text()
        for phrase in ("Scenario", "Input", "Observable pass condition", "00:42", "Revised",
                       "#broken", "Unverified", "without authorization"):
            self.assertIn(phrase, guide)
        fixture = (skill / "fixtures/interaction.html").read_text()
        self.assertIn("default-src 'none'", fixture)
        self.assertNotRegex(fixture, r"https?://|\bfetch\(|\bXMLHttpRequest\b")
        if shutil.which("node"):
            result = self.run_command("node", ROOT / "tests/ui-smoke.mjs", self.temp / "no browser")
            self.assertIn("UNVERIFIED", result.stdout)
            self.assertNotIn("OK", result.stdout)


if __name__ == "__main__":
    unittest.main()
