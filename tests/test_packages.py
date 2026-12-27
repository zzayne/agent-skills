import json
import shutil
import sys
import unittest

from support import OfflineCase, ROOT, snapshot


class PackageTests(OfflineCase):
    def validate(self, *args, ok=True, root=ROOT):
        return self.run_command(sys.executable, "-I", "-B", root / "tools/validate_skills.py",
                                *args, ok=ok)

    def test_collection_and_stale_readme(self):
        self.validate()
        staged = self.temp / "source copy"
        shutil.copytree(ROOT / "tools", staged / "tools", symlinks=True)
        shutil.copytree(ROOT / "skills", staged / "skills", symlinks=True)
        readme = staged / "README.md"
        readme.write_text((ROOT / "README.md").read_text().replace("skills/ui-acceptance/", "skills/old/"))
        self.assertIn("missing README entry", self.validate(root=staged, ok=False).stderr)

    def test_standalone_copies_default_and_custom_config(self):
        self.init_repo()
        for config in (self.home / ".codex", self.home / "custom config"):
            self.config = config
            cleanup = self.install("repo-cleanup")
            self.validate("--skill-dir", cleanup)
            self.assertEqual(snapshot(cleanup), snapshot(ROOT / "skills/repo-cleanup"))
            report = json.loads(self.cli("inventory", self.root).stdout)
            self.assertEqual(report["repositories"][0]["path"], self.main.name)
            self.assertFalse(report["walk_errors"])
            ui = self.install("ui-acceptance")
            self.validate("--skill-dir", ui)
            self.assertEqual(snapshot(ui), snapshot(ROOT / "skills/ui-acceptance"))

    def test_wrong_folder_depth_and_names(self):
        skill = self.install("repo-cleanup")
        for bad in ("", skill.parent, self.home, skill / "scripts", skill / "../repo-cleanup"):
            self.validate("--skill-dir", bad, ok=False)
        for name in ("wrong-name", "Bad_Name", "repo--cleanup", "nested/repo-cleanup"):
            bad = shutil.copytree(skill, skill.parent / name)
            self.validate("--skill-dir", bad, ok=False)

    def test_manifest_and_prompt_validation(self):
        skill = self.install("repo-cleanup")
        description = next(line for line in (skill / "SKILL.md").read_text().splitlines()
                           if line.startswith("description:"))
        for filename, old, replacement in (
            ("SKILL.md", "---", "--"),
            ("SKILL.md", "name: repo-cleanup", "name: ../escape"),
            ("SKILL.md", "description:", "name: repo-cleanup\ndescription:"),
            ("SKILL.md", description, 'description: ""'),
            ("agents/openai.yaml", "interface:", "interfaces:"),
            ("agents/openai.yaml", "Repo Cleanup", "  "),
            ("agents/openai.yaml", "$repo-cleanup", "$repo-cleanup-other"),
            ("agents/openai.yaml", "  short_description:", "  display_name:"),
        ):
            with self.subTest(old=old, replacement=replacement):
                file = skill / filename
                original = file.read_text()
                self.assertIn(old, original)
                mutated = original.replace(old, replacement, 1)
                file.write_text(mutated)
                self.validate("--skill-dir", skill, ok=False)
                file.write_text(original)

    def test_broken_or_escaping_links_including_nested_guides(self):
        skill = self.install("repo-cleanup")
        page = skill / "references/archive.md"
        original = page.read_text()
        outside = skill.parent / "outside.md"
        outside.write_text("outside the package")
        for target in ("missing.md", "../../outside.md", str(outside), "//server/file",
                       r"C:\temp\file", "%2e%2e/outside.md", "file:///outside", "a//b", ""):
            with self.subTest(target=target):
                page.write_text(original + f"\n[bad]({target})\n")
                self.validate("--skill-dir", skill, ok=False)
        page.write_text(original + "\n`python3 -B scripts/missing.py`\n")
        self.assertIn("missing.py", self.validate("--skill-dir", skill, ok=False).stderr)
        page.write_text(original)
        (skill / "references/orphan.md").write_text("unused")
        self.assertIn("unreferenced", self.validate("--skill-dir", skill, ok=False).stderr)

    def test_symlinks_in_path_and_package_are_never_followed(self):
        skill = self.install("repo-cleanup")
        alias = self.temp / "linked config"
        alias.symlink_to(self.config, target_is_directory=True)
        self.validate("--skill-dir", alias / "skills/repo-cleanup", ok=False)
        for name in ("SKILL.md", "references", "scripts/inventory.py", "agents/openai.yaml"):
            with self.subTest(name=name):
                file = skill / name
                outside = self.temp / file.name
                file.rename(outside)
                file.symlink_to(outside, target_is_directory=outside.is_dir())
                self.assertIn("symlink", self.validate("--skill-dir", skill, ok=False).stderr)
                file.unlink()
                outside.rename(file)
        (skill / "dangling").symlink_to(self.temp / "missing")
        self.validate("--skill-dir", skill, ok=False)


if __name__ == "__main__":
    unittest.main()
