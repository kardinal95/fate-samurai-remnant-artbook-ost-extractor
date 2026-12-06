#!/bin/sh
# CI's copy of the commit hooks' guards, for commits made with --no-verify or in a clone
# without the hooks: checks the changes and commit messages in BASE..HEAD.
# Usage: check-range.sh BASE [HEAD]

. "$(dirname "$0")/leaks.sh"

head=${2:-HEAD}
base=$1
# A new branch (an all-zero BASE) or a force push (BASE no longer in the history): check
# what the branch adds to main.
if ! git cat-file -e "$base^{commit}" 2>/dev/null; then
    base=$(git merge-base origin/main "$head")
fi
echo "Checking $base..$head"

status=0
report() {  # report TITLE TEXT
    if [ -n "$2" ]; then
        echo "::error::$1"
        echo "$2"
        status=1
    fi
}
report "Lines or file names that look like local paths or private tooling" \
    "$(leak_lines "$base" "$head"; leak_names "$base" "$head")"
report "Files that look like game data or exported output" "$(media_files "$base" "$head")"
report "Commit messages that mention local paths or private tooling" \
    "$(git log --format='%h %B' "$base..$head" | grep -E "$LEAK_RE")"
exit $status
