---
name: repo-cleanup
description: "Review, archive, and clean up local Git repositories and completed linked worktrees. Use when finding merged worktrees, organizing a development directory, comparing duplicate clones, assessing project dependencies, reclaiming disk space, or removing approved checkouts."
---

# Local repository cleanup

Help the user decide which projects to keep, where to clear generated files, and which repositories to archive or remove. Start with a read-only review of the directories they specify. For an analysis-only request, deliver the recommendations. If the user asks to confirm first, present the choices and wait.

**Approval required.** Stop after the review unless the user has explicitly approved the exact paths and actions. A candidate, a successful backup, or a previous review alone grants no permission to remove anything. Keep network checks opt-in. If approval, scope or recovery is unclear, keep the source and ask about that item.

For requests such as "clean up completed worktrees", use the [linked worktree review](references/worktrees.md). It uses the same workspace inventory and compares the exact checked-out commit with the default branch or a merged pull request. Return to the repository-wide workflow below when the user also wants to review whole clones.

## 1. Inventory the workspace

Run the following command from the installed skill directory. Set `workspace` to the directory under review. For multiple roots, scan each one and compare the results. The script requires Python 3.9+ and a Git version that supports `worktree list --porcelain -z`.

Use physical paths for the workspace, checkout and backup. The scripts reject empty paths, `..` components and symlinks in these arguments, including their parents. If an alias is rejected, verify its physical destination with the user before changing scope. Worktrees can share Git metadata outside the root. Limit scans to trusted local repositories since Git may run configured helpers or filters.

~~~sh
python3 -B scripts/inventory.py "$workspace" --sizes
~~~

- The JSON output identifies each repository by its relative path. By default the walk skips common dependency and build directories, symbolic links, and other mounted filesystems. Use `--all-dirs` to include directories skipped by name. Also inspect top-level directories missing from the inventory and distinguish projects, reference material, and generated output. Mark any area with access or Git errors as **Needs review**.
- Compare the HEAD commit date with local activity in the HEAD reflog, working tree changes, and the user's account of how they use the project. A stable tool may be used daily despite an old commit date. Report local activity as unknown when the reflog is unavailable.
- `changed_entries` and `untracked_entries` count Git status entries. An untracked directory may count as one entry. `allocated_kib` measures allocated space across the directory tree. Account for nested repositories, hard links, shared objects, and filesystem snapshots when estimating reclaimable space.

## 2. Assess each project's value and local data

Use the inventory to select projects for a closer look. Read their READMEs, project manifests, and relevant local configuration to answer these questions.

| Question | Evidence | What to report |
| --- | --- | --- |
| What uses this checkout? | Startup jobs, scheduled tasks, container mounts, path dependencies, and development tool settings | Name the consumer and the path it uses. Prefer keeping active dependencies. Changing a consumer is a separate action. |
| What is worth keeping? | Primary working copy, upstream reference, personal fork, reusable scripts, prototypes, research notes, or handoff material | Describe the value even for small directories. Recommend keeping, archiving, or consolidating copies as appropriate. Flag uncertain conclusions. |
| Are these copies interchangeable? | Directory names, remote identities, shared Git directories, branches, tags, stashes, and working tree differences | A shared remote identifies a candidate duplicate. Name the primary checkout by path. Keep or archive copies with unique data. |
| Can it be restored? | Staged and unstaged changes, untracked and ignored files, local commits and refs, stashes, and additional worktrees | Check each source of local-only data and explain how to recover it, even when Git reports a clean working tree. |
| How much space would it free? | Source allocation, exact rebuildable directories, archive volume, and measured archive size | Offer to clear generated files alone. For a same-volume archive, estimate net savings after subtracting its allocation. Moving a directory to the same volume's trash leaves the space pending release. |

Matching `common_group` values identify worktrees that share Git metadata. Count their stashes once. Use `remote_group_hint` to find possible duplicates. `commits_outside_cached_remotes` compares local HEAD, branches, and tags with **locally cached** remote refs. A value of `null` is inconclusive. A zero count still leaves remote ref names and local files to check. Before removal, verify the live remote or test the local backup as described in [Archiving and restoring a repository](references/archive.md).

## 3. Present a numbered list of choices

Assign each item a stable number and choose from **Keep**, **Clear specific directories**, **Archive then remove**, **Remove directly**, or **Needs review**. Include the workspace root and exact relative path, the project's purpose and supporting evidence, disk usage, unique data, known consumers, proposed action, and recovery source. Include parent directories for same-named repositories. Specify the archive destination and label unknown or estimated sizes.

Group items by purpose or maintenance status. Apply an organization, product, or name filter only when requested. Preserve the numbering when the user selects items and give new candidates new numbers. Proceed with paths and actions the user has explicitly approved. If you discover unique data, an active dependency, or ambiguity about the scope, return just the affected items for a decision.

## 4. Carry out and verify approved actions

1. Resolve physical paths, the common Git directory, and registered worktrees again. Compare paths, HEAD, working tree state, and local refs with what the user approved. Place backups outside every directory selected for removal. If the project has active writers, confirm how to pause them.
2. For cache cleanup, check each exact directory for tracked files and user-created data, and identify how to rebuild it. For archive-and-remove, follow the [archive guide](references/archive.md) and test restoration in a new empty directory. For direct removal, verify the agreed recovery source. Obtain explicit approval before permanently discarding any unique data.
3. Use platform tools on the approved paths. Use Git's worktree commands for linked worktrees, and resolve dependencies among primary, nested, and external checkouts first. If any archive or final check fails, keep that source and continue with independent approved items.
4. Check the original paths, remaining worktrees, and readable backups. Report each result, archive location, restore instructions, and measured disk change. When resuming interrupted work, inspect both source and destination and reuse verified backups. Keep archives private because they may contain credentials, history, and local settings. Omit personal absolute paths and remote credentials from shared reports.
