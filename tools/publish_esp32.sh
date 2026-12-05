#!/usr/bin/env bash
set -Eeuo pipefail
[[ "${GITHUB_REF:-}" == refs/heads/main ]]
[[ "$(gh api "repos/$GITHUB_REPOSITORY/branches/main" --jq '.commit.sha')" == "$GITHUB_SHA" ]]
v=$(cat firmware/VERSION)
tag="hub-fw-$v"
[[ "$v" =~ ^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]]
old_latest=$(gh api "repos/$GITHUB_REPOSITORY/releases/latest" --jq '.id')
old_assets=$(gh api "repos/$GITHUB_REPOSITORY/releases/latest" --jq '[.assets[]|{id,name,digest}]|sort_by(.id)')
# Never overwrite a version, nor allow a downgrade of the independently tracked firmware.
oldref=$(git ls-remote --refs origin refs/heads/esp32-ota-stable)
if [[ -n "$oldref" ]]; then
  git fetch --no-tags origin refs/heads/esp32-ota-stable
  predecessor=$(git rev-parse FETCH_HEAD)
  previous=$(git show "$predecessor:firmware-release.txt")
  python - "$previous" "$v" <<'PY'
import sys
old,new=sys.argv[1:]
assert old.startswith('hub-fw-')
assert tuple(map(int,new.split('.'))) > tuple(map(int,old[7:].split('.'))), 'firmware version not increasing'
PY
fi
[[ -z "$(git ls-remote --refs origin "refs/tags/$tag")" ]]
test -n "$OTA_PUBLIC"
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
printf '%s\n' "$OTA_PUBLIC" > "$d/public.pem"
python tools/firmware_release.py dist "$v" "$GITHUB_SHA" "$d/public.pem"
# Only these eight files may be released; no EXEs or legacy manifests.
assets=(FluxScope-Hub-rndis.bin FluxScope-Hub-ncm.bin FluxScope-Hub-rndis-ota.bin FluxScope-Hub-ncm-ota.bin FluxScope-Hub-web.bin ota-manifest.json ota-manifest.sig firmware-usb-manifest.json)
git tag "$tag" "$GITHUB_SHA"
git push origin "refs/tags/$tag"
gh release create "$tag" "${assets[@]/#/dist/}" --verify-tag --repo "$GITHUB_REPOSITORY" --title "FluxScope ESP32 V$v" --notes "首次使用现有 Windows 烧录工具手动选择完整 BIN（RNDIS 或 NCM），地址 0x0。后续在设备健康中心检测固件更新。固件及网页签名验证；其他 EXE 不更新。实机烧录、断电与回滚由用户验收。" --latest=false
mkdir "$d/download"
gh release download "$tag" --repo "$GITHUB_REPOSITORY" --pattern '*' --dir "$d/download"
for asset in "${assets[@]}"; do cmp "dist/$asset" "$d/download/$asset"; done
python tools/firmware_release.py "$d/download" "$v" "$GITHUB_SHA" "$d/public.pem"
[[ "$(gh api "repos/$GITHUB_REPOSITORY/releases/latest" --jq '.id')" == "$old_latest" ]]
[[ "$(gh api "repos/$GITHUB_REPOSITORY/releases/latest" --jq '[.assets[]|{id,name,digest}]|sort_by(.id)')" == "$old_assets" ]]
[[ "$(gh api "repos/$GITHUB_REPOSITORY/branches/main" --jq '.commit.sha')" == "$GITHUB_SHA" ]]
# Atomic index update, after released bytes and the old stable release are verified.
blob=$(printf '%s' "$tag" | git hash-object -w --stdin)
tree=$(printf '100644 blob %s\tfirmware-release.txt\n' "$blob" | git mktree)
export GIT_AUTHOR_NAME='FluxScope release bot' GIT_AUTHOR_EMAIL='actions@users.noreply.github.com'
export GIT_COMMITTER_NAME="$GIT_AUTHOR_NAME" GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"
parents=()
if [[ -n "${predecessor:-}" ]]; then parents=(-p "$predecessor"); fi
new=$(printf 'ESP32 stable %s\n' "$v" | git commit-tree "$tree" "${parents[@]}")
git push origin "$new:refs/heads/esp32-ota-stable"
echo "PASS: ESP32 $v independently published; unchanged legacy release $old_latest"
