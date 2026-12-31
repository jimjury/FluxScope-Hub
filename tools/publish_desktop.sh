#!/usr/bin/env bash
set -Eeuo pipefail
c=$1
case "$c" in flasher) name=FluxScope-ESP32-Flasher.exe;; manager) name=FluxScope-Manager.exe;; pc) name=FluxScope-PC.exe;; *) exit 2;; esac
[[ "$GITHUB_REF" == refs/heads/main ]]
[[ "$(gh api "repos/$GITHUB_REPOSITORY/branches/main" --jq '.commit.sha')" == "$GITHUB_SHA" ]]
v=$(tr -d '\r\n' < "desktop/versions/$c")
tag="hub-$c-$v"
branch="$c-stable"
oldref=$(git ls-remote --refs origin "refs/heads/$branch")
parents=()
prior=1.2.2
if [[ -n "$oldref" ]]; then
  git fetch --no-tags origin "refs/heads/$branch"
  predecessor=$(git rev-parse FETCH_HEAD)
  previous=$(git show "$predecessor:release.txt")
  [[ "$previous" == hub-"$c"-* ]]
  prior=${previous#hub-$c-}
  parents=(-p "$predecessor")
fi
python tools/version_policy.py "$c" "$prior" "$v"
[[ -z "$(git ls-remote --refs origin "refs/tags/$tag")" ]]
old=$(gh api "repos/$GITHUB_REPOSITORY/releases/latest" --jq '{id,assets:[.assets[]|{id,name,digest}]}')
export COMPONENT="$c" EXE="$name" VERSION="$v" TAG="$tag"
python - <<'PY'
import os,json,hashlib,pathlib,sys
sys.path.insert(0,'desktop')
import releases as R
p=pathlib.Path('dist')/os.environ['EXE']
data=p.read_bytes()
assert data[:2]==b'MZ'
m={'schema':1,'component':os.environ['COMPONENT'],'version':os.environ['VERSION'],'tag':os.environ['TAG'],'commit':os.environ['GITHUB_SHA'],'files':{p.name:{'size':len(data),'sha256':hashlib.sha256(data).hexdigest()}}}
R.validate_manifest(m,m['tag'])
(p.parent/'component-manifest.json').write_text(json.dumps(m,indent=2)+'\n')
PY
git tag "$tag" "$GITHUB_SHA"
git push origin "refs/tags/$tag"
notes="独立软件更新；首次从 V1.2.2 迁移请手动下载 EXE，关闭旧程序后替换。固件及其他软件不随本组件更新。"
if [[ "$c:$v" == manager:1.2.13 || "$c:$v" == flasher:1.2.8 ]]; then
  notes="$notes 本版采用已确认的浅色蓝灰原生界面，配置按任务分组与展开，保留原控制器、全部功能、确认、自动刷新、更新交接、回滚和备份安全门。范围与验收：https://github.com/$GITHUB_REPOSITORY/blob/$GITHUB_SHA/docs/UNIFIED_STYLE_RELEASE_CN.md"
fi
if [[ "$c:$v" == manager:1.2.14 || "$c:$v" == flasher:1.2.9 ]]; then
  notes="$notes 修复普通按钮辨识、持续悬停被周期刷新抹除、禁用状态与任务进度布局；进度只在任务中于预留反馈区出现，保留原状态/失败/重试/记录及安全门。烧录工具恢复下载目录选择/打开与引擎目录入口。PC V1.2.4不变。修改与验收：https://github.com/$GITHUB_REPOSITORY/blob/$GITHUB_SHA/docs/V1.2.34-RELEASE_CN.md"
fi
if [[ "$c:$v" == "pc:1.2.6" ]]; then
  notes="电脑入口V1.2.6配套固件V1.2.37发布，保留原地址、连接、更新、诊断和启动逻辑。观测台统一0.5×、1×、2×、最大四档，重新打开默认1×，新2×按最大速度70%调度；原推理值、真值、指标、SD和导出保留。倍速网页与本地执行器由服务器提供，仅替换PC EXE不会自动更新另一台电脑的服务；请通过现有管理器应用配套源码并重启服务。管理器V1.2.16和烧录工具V1.2.11不重发。Android原生浏览器兼容问题仍按未验收项记录。更新说明：https://github.com/$GITHUB_REPOSITORY/blob/$GITHUB_SHA/docs/V1.2.37-RELEASE_CN.md"
fi
gh release create "$tag" "dist/$name" dist/component-manifest.json --verify-tag --title "FluxScope $c V$v" --notes "$notes" --latest=false
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
gh release download "$tag" --pattern '*' --dir "$d"
cmp "dist/$name" "$d/$name"
cmp dist/component-manifest.json "$d/component-manifest.json"
[[ "$(gh api "repos/$GITHUB_REPOSITORY/releases/latest" --jq '{id,assets:[.assets[]|{id,name,digest}]}')" == "$old" ]]
[[ "$(gh api "repos/$GITHUB_REPOSITORY/branches/main" --jq '.commit.sha')" == "$GITHUB_SHA" ]]
blob=$(printf '%s' "$tag" | git hash-object -w --stdin)
tree=$(printf '100644 blob %s\trelease.txt\n' "$blob" | git mktree)
export GIT_AUTHOR_NAME='FluxScope release bot' GIT_AUTHOR_EMAIL='actions@users.noreply.github.com'
export GIT_COMMITTER_NAME="$GIT_AUTHOR_NAME" GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"
new=$(printf '%s stable %s\n' "$c" "$v" | git commit-tree "$tree" "${parents[@]}")
git push origin "$new:refs/heads/$branch"
echo "PASS: $c $v independent publication"
# Source deployment is separately gated by source-only-release.yml, including
# cross-platform storage, packaged desktop compatibility and released firmware.

