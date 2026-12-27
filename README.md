# Agent Skills

Each skill in this collection can be installed on its own. Its directory contains the instructions, scripts, and reference material it needs.

## Available skills

| Skill | What it does |
| --- | --- |
| [repo-cleanup](skills/repo-cleanup/SKILL.md) | Reviews local repositories and linked worktrees. Checks whether a worktree's current commit has landed, recommends what to keep or remove, and verifies repository backups before removal. |
| [ui-acceptance](skills/ui-acceptance/SKILL.md) | Turns a reported UI problem into observable pass conditions and verifies the interaction in a browser or on a device. |

## Use with Codex

Choose a skill from the [skills directory](skills/) and copy its whole folder into the `skills/` directory of your Codex configuration. Keep the name and all subdirectories. Check for an existing copy first and preserve local edits. The default example is `~/.codex/skills/ui-acceptance/SKILL.md`. A custom configuration directory uses the same `skills/<name>/SKILL.md` layout. Only Codex is documented here.

Try either prompt in a new chat.

~~~text
$repo-cleanup Review the repositories under ~/Dev. Identify projects worth keeping, duplicate clones, and cleanup candidates. Wait for my confirmation before making changes.
~~~

~~~text
$ui-acceptance After I dismiss the dialog, clicking Save does nothing. Reproduce the issue, fix it, and verify that I can save my changes.
~~~

## Validate a copy offline

From the repository root, run the [package validator](tools/validate_skills.py) with Python 3.9 or newer. The second command checks just one folder you have already staged. Set `config` to the physical path of that staging directory. Neither command installs or changes files.

~~~sh
python3 -I -B tools/validate_skills.py
python3 -I -B tools/validate_skills.py --skill-dir "$config/skills/ui-acceptance"
~~~

The collection check also verifies the README index. The validator accepts the flat, single-line string fields in this repository's front matter and `agents/openai.yaml`. Use JSON double quotes for ambiguous values. Use inline relative Markdown links and spell script paths as `scripts/name.py` from the skill root. Files in `references/`, `scripts/` and `fixtures/` must be reachable from `SKILL.md`. Symlinks, traversal and missing targets fail the check. External HTTP links are never fetched.

## Run the regressions

Use a POSIX shell, Python 3.9+, Git with `worktree list --porcelain -z`, `du -skx` and tar with `--no-recursion --null -T`. No Python packages, credentials, browser or network are required for the core suite.

~~~sh
python3 -I -B -m unittest discover -s tests -v
~~~

| Area | What the tests exercise |
| --- | --- |
| Packages | Both Codex directory examples, quoted paths with spaces, broken manifests, wrong prompts, missing files, symlinks and escaping references |
| Repository review | Installed CLI scripts, local-only Git evidence, dirty and unmerged branches, hidden changes, locks, external registrations, stale evidence and unchanged source snapshots |
| Approval and recovery | Explicit confirmation in the guides, blocked mutation commands, a separate non-forced Git removal of a disposable fixture, private archive creation, corruption checks, exact exclusions, test extraction and Git integrity |
| UI | [Two local scenarios](skills/ui-acceptance/fixtures/interaction.html) with a failing control and visible expected results, plus instructions for unavailable capabilities |

Each test uses a temporary home and synthetic data. Remote verification uses a local bare Git repository. GitHub PR results and SSH aliases are simulated. The scripts never remove a checkout. Review the [worktree](skills/repo-cleanup/references/worktrees.md) and [backup](skills/repo-cleanup/references/archive.md) instructions before any real action. A recommendation or a verified archive never authorizes removal.

For an optional browser run, pass the path of an existing Chromium-compatible executable to Node.js 18+.

~~~sh
node tests/ui-smoke.mjs "$browser"
~~~

The runner opens fresh local pages in a temporary profile and sends pointer and text input through a pipe. It checks the duration before Play and the saved title after closing a dialog. A missing browser reports `UNVERIFIED`. Follow the [manual steps](skills/ui-acceptance/SKILL.md) if automation is unavailable. The fixture simulates a player and in-memory edits. Live services, media decoding and physical devices require separate evidence.

The [CI workflow](.github/workflows/validate.yml) targets macOS and Linux, with an optional Chromium step on Linux. Local runs on macOS arm64 covered Python 3.9 with bsdtar, Python 3.14 with GNU tar, and quoted commands in sh, Bash and Zsh. Both UI scenarios ran in headless Chrome against the failing and passing pages. Linux and Windows execution remain unverified.
