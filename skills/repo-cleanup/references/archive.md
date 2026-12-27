# Archiving and restoring a repository

## Inspect before removal

Run these read-only checks in the candidate repository. Inspect individual entries as needed. Report counts, risks, and relevant paths. Keep file contents, stash messages, and remote URLs containing credentials out of shared reports.

~~~sh
git status --porcelain=v1 --untracked-files=all
git ls-files --others --ignored --exclude-standard --directory
git for-each-ref --format='%(refname) %(objectname)'
git reflog list
git stash list --format='%H'
git worktree list --porcelain
git submodule status --recursive
~~~

- Check directory names, remote URLs, and HEAD separately. For suspected duplicates, also compare other branches, tags, stashes, worktrees, and ignored files. Record the location and purpose of ignored data such as local databases, experiment inputs, notes, environment settings, and certificates.
- If the remote is the recovery source for direct removal, use `git ls-remote --refs <remote-name>` to compare the current branch and tag names and object IDs. To check whether a newer remote branch includes a local commit, obtain both objects in a separate temporary clone and run `git merge-base --is-ancestor <local-commit> <remote-tip>`. Mark the result as unverified if the remote is inaccessible or the evidence is incomplete. A verified local backup allows offline recovery when the user chooses it.
- Look for unpushed branches, a detached HEAD, older commits in reflogs, and all stash entries. A bundle created with `git bundle create "$bundle" --all` can supplement a backup of Git history. Recovery of working tree files, the index, repository configuration, and the full stash reflog requires additional data.
- Identify internal and external worktrees, submodules, external object stores, and other clones that borrow objects from this repository. Record the project and path of each active consumer. Obtain confirmation before stopping a service or changing a mount.

## Archive a standalone clone

**Approval required.** Confirm the source, destination and any exclusions before creating the archive. The script never removes the source. Removal requires explicit approval for that action, a tested restore and a final successful verification. On any mismatch keep the source.

Run the commands from the skill directory. Set `repo` to the approved repository's absolute path. Choose a private `backup_dir` outside every directory marked for removal. Set `backup_name` to a unique name, for example one that includes the parent directory, repository name, and date. Allow space for both the archive and a test restore. The system tar must support `--no-recursion --null -T`.

~~~sh
umask 077
mkdir -p "$backup_dir"
archive="$backup_dir/$backup_name.tar.gz"
python3 -B scripts/archive.py "$repo" "$archive"
python3 -B scripts/archive.py "$repo" "$archive" --verify
~~~

By default the archive contains the entire `.git` directory (including the index, refs, reflogs, and stashes) and all working tree files, including hidden, untracked, and ignored files. The script checks directory membership, regular file contents using SHA-256, file types, mode bits, and symbolic link targets. Creation fails if the source changes during verification, the archive is corrupt, or the destination already exists. A symbolic link preserves the link itself. Account separately for targets outside the repository. Archives are created with private permissions and may contain secrets. The script disables automatic AppleDouble metadata generation on macOS. Share the skill package independently.

With user approval, pass the same `--exclude-dir <exact-relative-directory>` arguments to both commands. Each excluded directory must be ignored by Git and contain no tracked files. Check that its contents can be regenerated and contain no unique local data. Record the path and the rebuild procedure. Excluding `build` omits the root-level directory and preserves other directories with that name.

## Test the restore and report the result

Extract the trusted archive you just created to a new empty directory outside all removal targets. Archive member paths are relative to the repository root.

~~~sh
restored=$(mktemp -d "$backup_dir/restore.XXXXXXXX")
tar -xzpf "$archive" -C "$restored"
git -C "$restored" fsck --full
git -C "$restored" rev-parse --verify HEAD
git -C "$restored" for-each-ref --format='%(refname) %(objectname)'
git -C "$restored" stash list --format='%H'
git -C "$restored" status --porcelain=v1 --untracked-files=all
~~~

Compare the results with the source. For a repository with no commits, compare refs and file contents and skip the HEAD check. Inspect important ignored files and local settings. Run the application's own read-only checks on data files where appropriate. For a running database such as SQLite, coordinate a pause in writes or use an application-consistent backup, then verify it with the database tools. When recovery depends on ACLs, extended attributes, resource forks, sparse file layout, or volume features, use a backup method that preserves them and test on the destination filesystem.

After confirming writes have stopped, run `--verify` again immediately before removal. If the project has been reopened or its state has changed, keep the source and make a fresh archive. Record the archive path, size, exact exclusions, and restore command. Once the test restore is complete, remove only the temporary restore copy created for this check and measure the change in disk usage.

## Layouts that need individual handling

- **Shared Git directories, linked worktrees, and submodules.** Compare `git worktree list --porcelain` with `git rev-parse --git-common-dir`. Preserve relevant working tree files and required shared metadata. Copying only a worktree's `.git` pointer leaves it dependent on the original location. Restore elsewhere and verify the relationships before changing the original worktree registration.
- **Bare repositories, mirrors, alternates, partial clones, LFS, and external object stores.** Check `objects/info/alternates`, promisor remote configuration, LFS storage paths, and actual object availability. A full directory archive contains only locally present objects. Fetch or separately preserve whatever the user needs for the versions they expect to recover. Test restoration without access to the original paths and object stores before removal.
- **Active databases, nested repositories, mount points, and special files.** Identify boundaries and dependencies, and use an appropriate backup method. The generic script rejects some of these layouts. Keep the source and report the reason when recovery cannot be verified.
