#!/usr/bin/env bash
set -Eeuo pipefail
[[ "${GITHUB_REF:-}" == refs/heads/main ]]
[[ "$(gh api "repos/$GITHUB_REPOSITORY/branches/main" --jq '.commit.sha')" == "$GITHUB_SHA" ]]
v=$(python -c 'from pathlib import Path; print(Path("firmware/VERSION").read_text(encoding="utf-8-sig").strip())')
tag="hub-fw-$v"
source_tag="v$v"
[[ "$v" =~ ^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]]
old_latest=$(gh api "repos/$GITHUB_REPOSITORY/releases/latest" --jq '.id')
old_assets=$(gh api "repos/$GITHUB_REPOSITORY/releases/latest" --jq '[.assets[]|{id,name,digest}]|sort_by(.id)')
# Never overwrite a version; the only correction exception is the explicitly authorized 1.3.0 -> 1.2.3.
oldref=$(git ls-remote --refs origin refs/heads/esp32-ota-stable)
if [[ -n "$oldref" ]]; then
  git fetch --no-tags origin refs/heads/esp32-ota-stable
  predecessor=$(git rev-parse FETCH_HEAD)
  previous=$(git show "$predecessor:firmware-release.txt")
  [[ "$previous" == hub-fw-* ]]
  python tools/version_policy.py esp32 "${previous#hub-fw-}" "$v"
fi
[[ -z "$(git ls-remote --refs origin "refs/tags/$tag")" ]]
[[ -z "$(git ls-remote --refs origin "refs/tags/$source_tag")" ]]
test -n "$OTA_PUBLIC"
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
printf '%s\n' "$OTA_PUBLIC" > "$d/public.pem"
python tools/firmware_release.py dist "$v" "$GITHUB_SHA" "$d/public.pem"
# Only these eight files may be released; no EXEs or legacy manifests.
assets=(FluxScope-Hub-rndis.bin FluxScope-Hub-ncm.bin FluxScope-Hub-rndis-ota.bin FluxScope-Hub-ncm-ota.bin FluxScope-Hub-web.bin ota-manifest.json ota-manifest.sig firmware-usb-manifest.json)
git tag "$tag" "$GITHUB_SHA"
git tag "$source_tag" "$GITHUB_SHA"
git push --atomic origin "refs/tags/$tag" "refs/tags/$source_tag"
notes="首次使用现有 Windows 烧录工具手动选择完整 BIN（RNDIS 或 NCM），地址 0x0。后续在设备健康中心检测固件更新。固件及网页签名验证；其他 EXE 不更新。实机烧录、断电与回滚由用户验收。"
notes="$notes Android 手机配网、设备登录与观测台工作区已加入；真实热点与 ESP32 验收尚待用户完成。烧录平台检测更新后下载最新固件即可获取完整 USB 镜像。配套共享服务源码需更新以使用服务器历史列表。实机清单：https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/ANDROID_V1.2.5_DEVICE_TEST_CN.md"
if [[ -f "docs/ANDROID_V${v}_QUICK_START_CN.md" ]]; then
  notes="$notes 当前版本手机连接与密码说明：https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/ANDROID_V${v}_QUICK_START_CN.md"
fi
if [[ "${previous:-}" == hub-fw-1.3.0 && "$v" == 1.2.3 ]]; then
  notes="$notes 版本编号纠正：V1.2.3 替代 V1.3.0，已烧录 V1.3.0 也必须通过 USB 重刷 V1.2.3；设备 OTA 防降级仍启用。"
fi
if [[ -f "docs/SD_CARD_GUIDE_CN.md" ]]; then
  notes="$notes 包含 2GB Micro SD FAT16/FAT32 资源读取、浏览器本地推理和结果 ZIP 写卡；取卡前请弹出。接线与使用：https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/SD_CARD_GUIDE_CN.md"
fi
if [[ -f "docs/CAMPUS_WIFI_CN.md" ]]; then
  notes="$notes V1.2.12：显示连接的Wi-Fi名称，合并同名同安全类型接入点，信号单位独立展示；新增手动10分钟校园网页认证通道及ESP32联网检测，缩小手机预测和回放栏，完善页面直达与浏览器返回。先连接或重连ESP32热点再在学校原站登录；校园现场与实体手机仍待实测，专用客户端/802.1X/禁止共享网络不保证兼容。使用说明：https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/CAMPUS_WIFI_CN.md"
fi
if [[ "$v" == "1.2.16" || "$v" == "1.2.17" ]]; then
  notes="默认进入SOC，新增同一观测台内的SOH独立片段任务和真实实验工具；保留完整曲线、原测试点与原评分定义。支持私有SOH资源包、合并SD目录、结果写卡及云端完整结果恢复。使用专业版或云端时同步更新服务器源码；管理器V1.2.6配套提供通用资源导入入口。PC和烧录器本次保留原版本。私有权重、数据不包含在公共固件或源码中。真实ESP32/SD供电、烧录、断电回滚和实体手机仍待用户实测。使用与更新：https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/SOC_SOH_TASKS_CN.md"
fi
if [[ "$v" == "1.2.17" ]]; then notes="$notes V1.2.17补修浏览器下载本地版入口，原V1.2.16 SD及私有导入包继续使用，无需重复制资源。"; fi
if [[ "$v" == "1.2.18" ]]; then notes="云端资源新增SOC/SOH及声明任务分类、全目录连续浏览与搜索，轻量索引按版本分块，详情和文件按需读取。SD跟随任务分类并兼容旧索引，原数据、权重和results保留；已有卡可使用同资源对应的目录补丁。请先更新服务器源码并重启，再更新固件。管理器V1.2.6、PC及烧录器V1.2.3不重新发布。私有资源不包含在公共源码和固件中。真实ESP32/SD供电、物理读写及现场网络未验证。使用与迁移：https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/RESOURCE_LIBRARY_CN.md"; fi
if [[ "$v" == "1.2.19" ]]; then notes="修复大SD资源目录长时间停留在读取状态：浏览目录不再逐个访问所有资源文件，实际选择文件时仍核对大小、版本及完整性。旧索引显示逐页进度；取消后核对设备忙碌状态，弹出和重新识别前等待当前读写结束。原资源和V1.2.18目录补丁继续使用，无需重复制数据与权重。只更新ESP32固件和内置网页，管理器V1.2.6、PC和烧录器V1.2.3不变，不要求仅为本次修复更新服务器。实板复现与修复验收边界见：https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/SD_DIRECTORY_FIX_CN.md"; fi
if [[ "$v" == "1.2.22" ]]; then notes="集中修复六类实板审计问题：核心脚本失败后的级联异常、云端SOH原权重名称、队列资源缺失的失败与继续策略、节点及授权初始化前的误查询、SD空选按钮、网络与健康页同址空令牌保存不一致。原模型、指标、实验数据和SD资源包不改；提交接受状态不明仍禁止自动重提。使用云端网页请同步服务器源码和本版本镜像，之后另行OTA并逐项复测原失败项。Manager V1.2.6、PC/Flasher V1.2.3二进制保持不变。新固件安装前不标为实板已通过。修复与验证顺序：https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/V1.2.22-ACCEPTANCE_CN.md 检查点：https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/V1.2.22-CHECKPOINT.md"; fi
if [[ "$v" == "1.2.28" ]]; then notes="新增同网及设备热点双流程扫码访问；网页仍使用设备密码登录。USB电脑可查看热点客户端和网页会话，分别退出登录、断开热点、保存或解除本设备热点MAC阻止规则。规则重启保留，USB提供显式恢复；不会停止已提交的服务器推理任务。同网设备只能撤销网页会话，不能替路由器断开Wi-Fi；随机MAC不保证永久识别手机。仅更新ESP32及内置网页，三个EXE与原数据/权重/SD资源不变。实体Android扫码/无线行为及ESP32安装、供电、回滚由用户实机验收。使用说明：https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/DEVICE_ACCESS_CN.md"; fi

if [[ "$v" == "1.2.31" ]]; then notes="十三项功能统一集成：有界OTA恢复、镜像优先、Wi-Fi退避、SD保存回执、资源预检、工作恢复、方案与批量、结果来源、进度估算、离线报告、分享和实时采集。请同步更新配套服务源码并重启，再同步完整镜像。其他EXE保留原版本，原数据、权重、SD资源不覆盖。实体仪器、手机、断电与长期稳定性按验收记录区分；软件测试不冒充硬件通过。使用说明：https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/WORKFLOW_GUIDE_CN.md 验收：https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/INTEGRATED_V1.2.31_CN.md"; fi

if [[ "$v" == "1.2.33" ]]; then notes="延续已确认的浅色蓝灰设备页面和完整观测台，保留V1.2.32全部功能及手机工作区；增加本次开机运行时间、显示坐标轴类型/范围及Pearson、Spearman、Kendall相关性分析。原推理、真值、评分、项目/记录仪、导出、权限和恢复逻辑保持。配套Manager V1.2.13与Flasher V1.2.8独立提供同风格原生界面；PC V1.2.4不变。请同步服务源码并重启，再同步固件镜像；设备手动确认签名OTA或通过USB完整烧录。旧正式与RC资产保留，不覆盖数据和权重。软件和实际打包产物已通过发布门禁；真实USB、无线、SD与断电回滚仍需设备验收。范围与验收：https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/UNIFIED_STYLE_RELEASE_CN.md"; fi
if [[ "$v" == "1.2.34" ]]; then notes="修复设备网页导航/在线状态、密码眼睛、重复健康浮层和长列留白；完善手机资源库、下载图标、视图选择反馈与横向预测轨迹。恢复观测台桌面/手机SD入口并保留原读取、加载、取消、弹出及显式重新识别。修复仪器模板异步按钮与确认框导航恢复，保留V1.2.32原功能、模型、评分、真值、轴/相关性和导出。新增Pico+INA219+DS18B20电池原始采样示例与显式网页模板，硬件精度/稳定性及既有uart_error仍待实测。配套Manager V1.2.14、Flasher V1.2.9独立更新，PC V1.2.4不变。同步服务源码并重启、同步镜像后，在设备健康与更新中人工确认签名OTA，或下载完整USB镜像烧录。旧资产及原SD资源不覆盖。软件测试与真实EXE/发布字节核验按门禁执行，新代码尚未实板验收。修改、安装与验收范围：https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/V1.2.34-RELEASE_CN.md"; fi
if [[ "$v" == "1.2.37" ]]; then notes="网页、手机和PC工作台统一0.5×、1×、2×、最大四档，重新打开默认1×，新2×按最大速度70%调度；保留模型、真值、评分、SD资源和完整导出。手机内容弹窗恢复原生四边约束，移除混合缩放单位的尺寸计算。配套PC V1.2.6独立发布；管理器V1.2.16、烧录工具V1.2.11及历史资产保留。先用现有管理器应用配套源码并重启，再同步固件镜像；签名OTA仍需在设备确认。软件与发布字节按门禁校验，不代表OPPO原生浏览器显示、Chrome整进程退出或百度入口已实机通过；实体仪器和项目维护凭据限制继续记录。本次未执行实板OTA。更新及验收边界：https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/V1.2.37-RELEASE_CN.md"; fi
if [[ "$v" == "1.2.39" ]]; then notes="修复可复现的SPIFFS已删除块回收失败路径，采用有界回收和小写入窗口；检查底层擦除结果，增加回收前后/失败时连续内存与页块状态、写入/关闭/SPIFFS/Flash原始错误及逐文件关闭后SHA读回。签名、分区、回滚、用户配置与SD资源保留。仅更新固件与健康页诊断，PC及两款EXE不重发。旧镜像RAM副本连续3MiB写入与251个原文件保留、两种USB模式交叉编译及三内核健康页模拟回归通过，不代表实板新OTA已通过；历史首发内存瞬态仍待诊断快照判定。首次安装仍由旧版执行写入，若旧回收错误重现不要反复重试。安装与完整验收边界：https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/V1.2.39-RELEASE_CN.md"; fi
if [[ "$v" == "1.2.40" ]]; then notes="修复历史USB根目录网页与活动槽重复占用后续OTA空间：仅在应用和活动槽确认有效、目标归档已验证且旧副本/活动文件/目标包长度及SHA256三方一致时退役旧副本；保留差异、隐藏、未列名文件和活动槽。沿用有界GC、底层错误检查、关闭后读回、75%容量保护、签名与回滚；补充退役计数和健康页回旧版本后的等待结束。仅更新固件及配套网页，Manager V1.2.17、Flasher V1.2.11和PC V1.2.6沿用现有资产。当前旧写入器已受容量阻碍的设备需先核实迁移方案，不能指望尚未安装的新版本先清理。主机故障/容量回归、三浏览器及两种构建通过；原异常复位原因、连续多轮升级与本版本实板OTA按实际验收另记，不提前标为通过。同步正式镜像后人工确认OTA，或使用完整USB镜像；原配置、SD和科研资产不覆盖。范围与验收：https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/V1.2.40-RELEASE_CN.md"; fi
if [[ "$v" == "1.2.41" ]]; then notes="OTA performance: reuse an exact SHA-verified inactive web slot without webpage GC/rewrite; stage and verify the complete app before erasing, then write through bounded internal 16KiB/4KiB buffers. Preserve signatures, capacity checks, closed-file readback, identity and rollback. Firmware only; Manager 1.2.17, Flasher 1.2.11 and PC 1.2.6 assets are unchanged. Installing this release still uses the old writer; improvements apply to subsequent upgrades. Host operation counts are not measured ESP32 speed; hardware timing and consecutive/power-loss tests remain pending. Sync the official mirror before manual OTA. Details: https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/V1.2.41-RELEASE_CN.md"; fi
if [[ "$v" == "1.2.42" ]]; then notes="V1.2.42 keeps V1.2.41 firmware and webpage functionality unchanged; only the firmware version and release metadata are updated, with newly built and signed artifacts. This release does not contain the HTTP receive/timeout repair under investigation. The V1.2.40-to-V1.2.41 application download failure remains unresolved; no successful hardware OTA or speed improvement is claimed. Firmware only; Manager 1.2.17, Flasher 1.2.11 and PC 1.2.6 are unchanged. Sync the official cloud mirror after publication, then perform a separately confirmed hardware OTA test. Preserve signatures, capacity protection, partitions, anti-downgrade and rollback. Details: https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/V1.2.42-RELEASE_CN.md"; fi
if [[ "$v" == "1.2.43" ]]; then notes="Fix OTA observation ending before the device operation: retain the target across observation/network timeouts and confirm coherent device/OTA identity without automatic resubmission. Bulk payload reads resume transient EAGAIN on the same response under the existing deadline and retry budget. A build-local IDF 5.5.3 adapter corrects zero-read EOF, transport result classification and ignored body-callback failures; preserve transport and payload errors separately. HTTPS, signatures, full SHA256, capacity, partitions, anti-downgrade and rollback remain enforced. Firmware only; Manager 1.2.17, Flasher 1.2.11 and PC 1.2.6 are unchanged. Sync the official mirror after publication before separately confirmed hardware OTA. Installing this version still uses the currently running receiver; new receiver hardware validation and prior network-failure boundaries remain pending. Details: https://github.com/$GITHUB_REPOSITORY/blob/$source_tag/docs/V1.2.43-RELEASE_CN.md"; fi
gh release create "$tag" "${assets[@]/#/dist/}" --verify-tag --repo "$GITHUB_REPOSITORY" --title "FluxScope ESP32 V$v" --notes "$notes" --latest=false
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
# Preserve the erroneous version's assets and tag while clearly marking it superseded.
if [[ "${previous:-}" == hub-fw-1.3.0 && "$v" == 1.2.3 ]]; then
  gh release view hub-fw-1.3.0 --repo "$GITHUB_REPOSITORY" --json body --jq '.body' > "$d/superseded-notes.md"
  printf '\n\n## 版本编号已纠正\nV1.3.0 已由 V1.2.3 替代。请使用 V1.2.3 完整 USB 镜像；已安装 V1.3.0 的设备也须通过 USB 重新安装，OTA 不允许降级。历史资产保留。\n' >> "$d/superseded-notes.md"
  gh release edit hub-fw-1.3.0 --repo "$GITHUB_REPOSITORY" --title "FluxScope ESP32 V1.3.0（已由 V1.2.3 替代）" --notes-file "$d/superseded-notes.md" --latest=false
fi
echo "PASS: ESP32 $v independently published; unchanged legacy release $old_latest"
bash tools/publish_source_index.sh
