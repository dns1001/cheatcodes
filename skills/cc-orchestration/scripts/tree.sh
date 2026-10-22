#!/bin/sh
# Prints a git tree id of the whole working tree, including untracked non-ignored files, without touching the real index.
set -e
index=$(mktemp)
trap 'rm -f "$index"' EXIT
rm -f "$index"
src=$(git rev-parse --git-path index)
if [ -f "$src" ]; then cp "$src" "$index"; fi
GIT_INDEX_FILE="$index" git add -A
GIT_INDEX_FILE="$index" git write-tree
