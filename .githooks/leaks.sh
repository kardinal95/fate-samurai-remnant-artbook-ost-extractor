# Shared by pre-commit and commit-msg. The patterns stay generic on purpose, since this file
# is public; both hooks skip the .githooks folder, because these patterns would match it.
#
# A drive path with either slash (C:\x, C:/x), a user folder in any style (\Users\, /c/Users/,
# /home/), a UNC share (\\server\share), the private kb tool.
LEAK_RE='(^|[^A-Za-z0-9])[A-Za-z]:[\/]|[\/](Users|home)[\/][^\/[:space:]]|(^|[[:space:]"'"'"'(=])[\][\][A-Za-z0-9._$-]+[\]|kb-mcp'
