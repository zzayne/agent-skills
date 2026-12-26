# Review completed worktrees

From the skill directory, run the offline inventory for the user's workspace. The script groups registered worktrees by common Git directory, lists external registrations, and inspects checkouts discovered inside the scan root. It never removes anything. A typical request is “Which of my worktrees are finished? Show me the list before removing any.”

~~~sh
python3 -B scripts/worktrees.py "$workspace"
~~~

For current merge evidence, use one of these read-only network checks only when the user authorizes it. Otherwise report cached evidence and keep the worktrees.

~~~sh
python3 -B scripts/worktrees.py "$workspace" --verify-remote
python3 -B scripts/worktrees.py "$workspace" --github-prs
~~~

- **Offline** compares HEAD with the cached default branch, if known. All worktrees stay in the keep list until there is current evidence.
- **Verify remote** reads the default branch and commit advertised by `origin` in a single `git ls-remote` call. It checks whether the worktree HEAD is an ancestor of that commit. If Git cannot read the remote or lacks the objects needed to prove ancestry, keep the worktree for review. A normal fetch, if authorized, can make missing objects available for a new scan.
- **GitHub PRs** also handles squash and rebase merges. It uses an authenticated `gh` CLI for github.com origin URLs, including SSH aliases that resolve to github.com. It matches the exact PR head SHA and base branch and checks that the PR's recorded merge commit belongs to the current default branch history. Reused branch names, later commits, unavailable evidence, and an inconclusive PR search do not qualify through this path.

Read the reason for every entry. The main or bare checkout, paths outside the scope, locked or prunable registrations, detached checkouts, and working trees with pending operations or changed, untracked, or ignored files stay in place. Sparse/assume-unchanged index entries, submodules, worktree-specific refs, and reflog-only commits require separate review. A candidate still needs the ordinary dependency check for services, local configuration, active writers, nested repositories or mounts, and user-owned files. Inspect any per-worktree Git configuration or custom files in its administrative directory before removal.

Show a numbered list with the exact path, branch, HEAD, base branch and SHA, merge evidence, and known blockers. Group external registrations separately. Obtain confirmation for the exact candidates. Immediately before removal, rerun the live check and compare the approved path, repository, branch, HEAD, and evidence. Resolve any changed or missing evidence first.

**Approval required.** A `candidate` is a recommendation. If the selection is missing or the path, HEAD, branch, merge evidence or local state has changed since confirmation, stop and get a new decision. For an approved candidate that still passes all checks, use the confirmed primary checkout and exact linked worktree path.

~~~sh
git -C "$primary" worktree remove -- "$approved_worktree"
git -C "$primary" worktree list --porcelain
~~~

Use the ordinary, non-forced removal and keep the branch. Avoid blanket pruning, branch deletion, or removing a directory by hand. If Git refuses, report the reason and keep that item. Check the path and registration after each removal, then report the result.
