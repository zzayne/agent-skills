# Agent Skills

Each skill in this collection can be installed on its own. Its directory contains the instructions, scripts, and reference material it needs.

## Available skills

| Skill | What it does |
| --- | --- |
| [repo-cleanup](skills/repo-cleanup/SKILL.md) | Reviews local repositories and linked worktrees. Checks whether a worktree's current commit has landed, recommends what to keep or remove, and verifies repository backups before removal. |
| [ui-acceptance](skills/ui-acceptance/SKILL.md) | Turns a reported UI problem into observable pass conditions and verifies the interaction in a browser or on a device. |

## Use with Codex

Download or clone this repository. Choose a skill from the [skills directory](skills/) and copy its entire folder into the `skills/` directory of your Codex configuration, for example `~/.codex/skills/ui-acceptance/`. Try either prompt in a new chat.

~~~text
$repo-cleanup Review the repositories under ~/Dev. Identify projects worth keeping, duplicate clones, and cleanup candidates. Wait for my confirmation before making changes.
~~~

~~~text
$ui-acceptance After I dismiss the dialog, clicking Save does nothing. Reproduce the issue, fix it, and verify that I can save my changes.
~~~
