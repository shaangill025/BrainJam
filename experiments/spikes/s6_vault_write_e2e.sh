#!/bin/bash
# S6: Git as the wiki transaction log. Checks: (a) core.hooksPath is not cloned, (b) human lines are detectable with blame,
# (c) an interrupted agent edit is recoverable, (d) `--no-verify` bypasses a hook. Temp dirs only.
set -u; T=$(mktemp -d); trap 'rm -rf "$T"' EXIT; cd "$T"; git init -q v; cd v; mkdir -p .githooks wiki
printf '#!/bin/sh\necho HOOK >&2; exit 1\n' > .githooks/pre-commit; chmod +x .githooks/pre-commit
A(){ git -c user.name=brain-agent -c user.email=agent@local "$@"; }; H(){ git -c user.name=human -c user.email=human@local "$@"; }
printf 'Agent line one.\nAgent line two.\n' > wiki/p.md; git add -A; A commit -qm "ingest" ; git config core.hooksPath .githooks
git clone -q . ../clone; echo "a_hooksPath_in_clone=[$(git -C ../clone config core.hooksPath)]"
echo "My own note: verified on prod." >> wiki/p.md; git add -A; H commit -qm x 2>/dev/null; echo "hook_blocks_commit_exit=$?"
H commit -q --no-verify -m "human: manual edits"; echo "d_no_verify_bypasses_exit=$?"
BASE=$(git rev-parse HEAD); printf 'Agent line one, revised.\nAgent line two.\n' > wiki/p.md   # agent drops the human line
echo -n "b_human_lines_removed_by_agent="; git blame --line-porcelain $BASE -- wiki/p.md | awk '/^author /{a=$2} /^\t/{if(a=="human")print substr($0,2)}' | while IFS= read -r l; do grep -qxF -- "$l" wiki/p.md || echo "[$l]"; done
git restore --source=$BASE --staged --worktree . ; git diff --quiet $BASE && echo "c_interrupted_edit_restored=true"
