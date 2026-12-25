# Shared by the pre-commit and commit-msg hooks and by CI (check-range.sh). The patterns stay
# generic on purpose, since this file is public; the checks skip the .githooks folder, because
# these patterns would match it.
#
# A drive path with either slash (C:\x, C:/x), a user folder in any style (\Users\, /c/Users/,
# /home/), a UNC share (\\server\share), the private kb tool.
LEAK_RE='(^|[^A-Za-z0-9])[A-Za-z]:[\/]|[\/](Users|home)[\/][^\/[:space:]]|(^|[[:space:]"'"'"'(=])[\][\][A-Za-z0-9._$-]+[\]|kb-mcp'

# The one made-up path the docs, help and tests may show: D:\My Games, also with its backslash
# escaped. Only these characters are ignored; the rest of the line is still checked.
LEAK_EXAMPLE='D:[\]{1,2}My Games([^A-Za-z0-9._ -]|$)'

# Each check takes what to diff, as git diff does: --cached for staged changes, or BASE HEAD.

# Added lines that look like local paths or private tooling, as "file: line".
leak_lines() {
    git diff -U0 --no-color --diff-filter=ACMR "$@" -- . ':(exclude).githooks' \
        | awk '/^\+\+\+ b\// { f = substr($0, 7); next } /^\+/ { print f ": " substr($0, 2) }' \
        | sed -E "s/$LEAK_EXAMPLE/<example>\\1/g" \
        | grep -E "$LEAK_RE"
}

# Added or renamed file names that look like local paths.
leak_names() {
    git diff --name-only --diff-filter=ACR "$@" | grep -E "$LEAK_RE"
}

# Game data and exports: the repo holds only text, so any binary file (git counts no lines
# for those) and the game's and the exports' file types.
media_files() {
    (git diff --numstat --diff-filter=ACMR "$@" | awk -F '\t' '$1 == "-" { print $3 }'
     git diff --name-only --diff-filter=ACMR "$@" \
         | grep -iE '\.(fdata|file|rdb|rdx|bin|g1t|ktsr|kvs|ogg|flac|mp3|wav|png|jpe?g|dds|pdf|m3u8?)$') \
        | sort -u
}
