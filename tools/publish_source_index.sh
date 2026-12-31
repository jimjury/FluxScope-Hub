#!/usr/bin/env bash
# Call only after the caller's main-source regression and released-byte checks.
set -Eeuo pipefail
[[ "$GITHUB_REF" == refs/heads/main ]]
[[ "$GITHUB_SHA" =~ ^[0-9a-f]{40}$ ]]
[[ "$(gh api "repos/$GITHUB_REPOSITORY/branches/main" --jq '.commit.sha')" == "$GITHUB_SHA" ]]
ref=refs/heads/source-stable
git fetch --no-tags origin "$ref"
parent=$(git rev-parse FETCH_HEAD)
previous=$(git show "$parent:release.txt")
if [[ "$previous" == "$GITHUB_SHA" ]]; then echo 'PASS: source index already current'; exit 0; fi
[[ "$previous" =~ ^[0-9a-f]{40}$ ]]
blob=$(printf '%s\n' "$GITHUB_SHA" | git hash-object -w --stdin)
tree=$(printf '100644 blob %s\trelease.txt\n' "$blob" | git mktree)
export GIT_AUTHOR_NAME='FluxScope release bot' GIT_AUTHOR_EMAIL='actions@users.noreply.github.com'
export GIT_COMMITTER_NAME="$GIT_AUTHOR_NAME" GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"
new=$(printf 'Tested source %s\n' "$GITHUB_SHA" | git commit-tree "$tree" -p "$parent")
if ! git push origin "$new:$ref"; then
  # Desktop and firmware publishers can finish the same main commit together.
  git fetch --no-tags origin "$ref"
  [[ "$(git show FETCH_HEAD:release.txt)" == "$GITHUB_SHA" ]]
fi
echo "PASS: independent tested source $GITHUB_SHA"
