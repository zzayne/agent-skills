# Agent Skills

Each skill in this collection can be installed on its own. Its directory contains the instructions, scripts, and reference material it needs.

## Available skills

| Skill | What it does |
| --- | --- |
| [repo-cleanup](skills/repo-cleanup/SKILL.md) | Reviews local repositories and linked worktrees. Checks whether a worktree's current commit has landed, recommends what to keep or remove, and verifies repository backups before removal. |

## Use with Codex

Download or clone this repository. Copy the entire [repo-cleanup directory](skills/repo-cleanup/) into the `skills/` directory of your Codex configuration, for example `~/.codex/skills/repo-cleanup/`. Try the following prompt in a new chat.

~~~text
$repo-cleanup Review the repositories under ~/Dev. Identify projects worth keeping, duplicate clones, and cleanup candidates. Wait for my confirmation before making changes.
~~~
