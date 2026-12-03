# 虚拟机极速部署（Tailscale Funnel）

1. 在 Windows 虚拟机解压源码，将自己的 `SOC_View.zip` 放在 `START_VM.cmd` 旁边（或者直接拖放至该脚本）。保留兼容的 Python 环境。双击 `START_VM.cmd`。首次运行自动导入原始资源、创建私有随机只读令牌、启动原 FluxScope 本地界面（8879）和只读资源服务（8766），并尝试启用 Tailscale Funnel。无需 Docker、域名或新增设备。关闭终端会停止服务；Funnel 的后台配置可能保留。新增资源后重启服务以更新索引。
2. Tailscale 首次提示授权时，在浏览器完成授权。命令行显示的 `https://...ts.net` 是 ESP32 远程连接地址；`100.x.x.x` 不是。`tailscale funnel status` 可查看真实地址。若启动脚本不能启用，保持资源服务运行，另外打开 PowerShell 执行 `tailscale funnel --bg 8766`。禁止将 8879 暴露到公网。
3. 先在浏览器访问 `http://127.0.0.1:8766/health`；再从不同网络（如手机移动网络）访问实际 Funnel URL 加 `/health`，应看到 JSON `status: ok`。`/api/resources` 无令牌必须返回 401。这两项是快速网络/授权验收，不代表 ESP32 已经工作。
4. GitHub Actions 固件构建成功后，下载对应 USB 配置的合并 bin，使用 ESP32-S3/16 MB、地址 0x0 烧录（先备份原固件，COM 口下载，USB 原生口使用）。Windows 10 优先验证 RNDIS；NCM 候选供兼容系统。实机尚未验收。
5. USB 连上使用端电脑后，浏览器打开 `http://192.168.10.1`，进入网络管理，连接 Wi-Fi，填写实际 Funnel HTTPS 根地址及虚拟机 `private/read-token.txt` 的令牌，保存并测试资源目录。推理电脑运行 `START_LOCAL.cmd`，选择本地/远程混合资源。使用 Python/Conda 推理仍需要兼容环境。

Funnel 是公网入口；只读 API 使用 Bearer 令牌，禁止公网文件夹列表、上传、删除、Python 执行和推理。勿分享令牌、私有 ZIP 或运行记录。停止对外访问：`tailscale funnel --https=443 off`（仅在确认该映射属于本项目时执行）。宿主机/虚拟机需要保持开机和联网；Funnel 带宽受限。

## RNDIS 构建兼容性

ESP-TinyUSB 2.0.1 的默认网络封装和描述符仅支持 NCM；RNDIS 配置不自动链接网络收发实现。RNDIS 候选固件改用 TinyUSB 原生 ECM/RNDIS 类、独立 RNDIS 描述符及有界发送队列；NCM 保留原网络封装。两种配置均须通过 CI，Windows 10 USB 枚举、DHCP、网页和实际资源下载仍需实机验证。不要将 CI 成功视为硬件验收。

## 2026-12-01 响应速度 / 资源目录优化
更新既有虚拟机时只替换 `tools/share_vm.py`，停止旧 START_VM 进程并重新运行 START_VM.cmd。保留 private/read-token.txt、runtime/library、runtime/config、runs，不重新导入数据，不改变 Funnel 地址。新固件目录按组分页、搜索；旧客户端 `/api/resources` 仍可获取完整目录。新固件使用独立异步下载任务，静态文件 gzip 与短期缓存。首次打开新固件后 Ctrl+F5。实际传输性能和 Failed to fetch 是否消失需实机验证。

## Hub 3: stability candidate
The cloud directory uses compact metadata, eight entries per request, in-session page caching, explicit single-operation guards and bounded timeouts. Download labels omit hash filenames. Device diagnostics and confirmed soft restart preserve NVS. The VM resource service no longer exits when the optional local UI exits or its port is occupied. Update the paired VM scripts from the same commit. Diagnostics distinguish network/TLS, upstream HTTP, clock and USB busy-drop counts; physical validation remains required. No secrets are printed by the updated launcher.

### Parquet optional transport
When pandas and pyarrow are available in the VM's existing environment, data CSVs are converted to Snappy-compressed Parquet on indexing, cached by original SHA256 and accepted only if exact pandas round-trip validation passes and size decreases. The portal prefers Parquet; the local professional runtime uses it when pyarrow is installed. Original CSV and model/scaler files remain untouched. If conversion is unavailable or not smaller, original file is retained. Install pyarrow in the selected environment only if needed. Weight files remain native PyTorch or .flux.json; no lossy quantization.

## Hub 4 manager candidate
The read-only gateway publishes private local request metrics (counts, transfer bytes, status, latency, active requests); no token or URL query is recorded. gzip catalog negotiation and queued RNDIS retries are performance changes requiring USB hardware validation. Parquet v2 cache stores verified digests and compression statistics; original CSV remains authoritative.

## Windows 管理器与烧录器（Hub 4）
- GitHub Actions → Build Windows portable tools：下载 FluxScope-Manager-Windows、FluxScope-ESP32-Flasher-Windows。管理器 EXE 放在原有项目根目录；烧录器可独立运行。管理器使用现有 Python/Conda 执行推理与资源服务，烧录器打包独立 esptool。首次部署前关闭旧 START_VM / START_LOCAL 或旧版管理器启动的服务。
- 管理器：选项目目录和已有 Python；检测更新 → 应用源码更新（两个服务必须停止）；安装 Parquet 依赖（如缺失）→ 准备全部数据缓存 → 启动全部 → 检查本地/公网。现有 Funnel 不需重配，如未启用可点击开启。旧资源和 token 保留。
- 令牌更新需停止服务，重新启动后在 ESP32 保存新 token。下载和推理未完成时不要关闭服务。管理器仅停止它创建的进程，不终止其他应用。
- 诊断：VM 请求指标写入 private/service-metrics.json；设备侧仍通过 USB 网页 /api/device/diagnostics 查看 Wi-Fi、TLS、USB 重试与内存。VM 无法直接读取不在其 USB 网络上的 ESP32 私有诊断接口。
- GitHub 更新以固定 commit 下载，保护 runtime/config、runtime/library、private、runs；更新备份位于 private/updates。管理器 EXE 本身仍从 Actions 下载替换，不做运行中自替换。原始 SOC_View.zip 不会上传。自动压缩缓存优先较小且数值无损的 Parquet；不更改原始权重。实际速度、串口与硬件需现场验证。

## Unified stable updates
From the first Hub stable Release onward, both Windows tools check GitHub Releases rather than downloading expiring Actions artifacts or untested main commits. The flasher shows its embedded esptool, downloads RNDIS/NCM firmware with size/SHA256 checks and sets the BIN field; flashing always needs user confirmation. The manager updates paired source from the release commit. Both can update their own EXE after confirmation, preserving a .previous backup. Source and data are separate. First migration from earlier EXEs requires one manual download; actual Windows/USB validation remains necessary. Release checks are HTTPS and SHA256 based, not independent code signatures.

### Update lookup without REST API rate limits
Both desktop tools now read the public stable release manifest directly from `https://github.com/jimjury/FluxScope-Hub/releases/latest/download/manifest.json` instead of `api.github.com`. The manifest tag is validated and all selected downloads still require exact length and SHA256 verification. No GitHub account or token is required. GitHub download/CDN or proxy restrictions may still occur; use the release page or local BIN selection if necessary. Old API-limited executables need a one-time manual replacement.

## Hub 5: direct transfer and opt-in VM inference
Update the manager/source/firmware together. In Manager install Parquet dependencies in the selected environment, prepare all data caches, and start both services. Snappy Parquet is preferred after exact round-trip validation, even where a small CSV happens to be smaller. Conversion fallback reasons are visible. USB pages fetch each compact group once; filtering/paging are local. When the host PC has internet, open the direct HTTPS workspace from the device page and enter the read token again; the PC downloads directly from Funnel, avoiding USB/Wi-Fi proxy. Offline PCs use the USB route. Direct downloads are length/SHA256 verified. Enable remote inference explicitly in Manager and copy the independent compute token; use cloud inference page to select compatible registered built-in model, weight and normalized data. CPU/full sequence only, one local/remote run at a time, no remote code or interpreter selection. Only chart samples/metrics return; full result remains on VM. Gateway restart loses the in-memory remote job mapping (results remain in local run history). Disable compute if unused; rotate any exposed read token. No general remote admin interface is exposed. Real hardware throughput and complete archive validation still required.

Browser regression verifies cached pagination and search without extra HTTP calls and the remote job page's actual callbacks using a simulated USB gateway. The CPU integration test uses synthetic 64-point GRU data and compares returned results with the full prediction file. No private experiment data is committed. Remote task chart recovery is possible by task ID until the VM gateway restarts; full run artifacts remain in the VM. Current remote computation is CPU only, and only registered built-in architectures are supported; non-recurrent models have a lower maximum row count to bound compute cost.

### Display-only curves
The local/browser observatories and remote results page share the same three compact controls: prediction, truth and initialization. Initialization hides prediction rows below the recorded warmup count only; it never truncates model input, truth, exported numerical data or score calculations. PNG exports follow visible traces. Remote result payload includes the run's recorded warmup; old gateways without this field disable that control.

### USB device entry helper (Windows)
The existing Flasher includes an optional '设备插入提醒' helper window that can run independently while minimized. It detects the fixed local USB interface and FluxScope status response, prompts once per observed connection, offers open/copy, and optionally starts at Windows sign-in only with user consent. No driver/network-policy changes or forced browser navigation. The desktop URL shortcut works without the helper. Close the helper before updating the Flasher EXE. An unconfigured PC cannot reliably auto-open a page from RNDIS alone; the portable helper must first run. No extra hardware required.

Device entry starts minimized when explicitly enabled at Windows sign-in. A temporarily busy/unresponsive device status endpoint does not count as a physical disconnect, avoiding repeated prompts during transfers. Windows CI also launches the bundled reminder window in a separate smoke-test mode without requiring an ESP32.

### Large catalog USB regression
The resource browser now requests at most 24 entries per network transfer (two 12-row pages), caches up to 64 blocks in page memory, and uses server-side search. Switching back and revisiting cached blocks do not fetch again; explicit refresh invalidates that group's cache. Failed page navigation preserves the last usable page. Catalog GETs retry at most once after transient failures, with bounded status polling; job POSTs are never replayed. Remote inference uses a selection-only catalog without weight file hashes/config/scalers. The VM and firmware should be updated together. Wi-Fi password has a local visibility toggle, masked by default and reset on successful connection or page hiding. A simulated 756-weight regression checks switching, pagination, transient 429/504 recovery and password controls. Actual USB throughput and network-specific timeouts still require hardware validation.

### Desktop update wording and direct version jumps
The two Windows tools use the compact label `检测更新`. Decorative English subtitles are removed; user-facing update messages use neutral wording while retaining error codes, version IDs and actionable diagnostics. The download transport is unchanged. The latest stable manifest selects a complete EXE/BIN and a fixed source commit; compatible older installations can skip intermediate releases. This is not a guarantee for legacy clients with incompatible update protocols or unavailable network access; those need the manual replacement path.

### 独立电脑访问
更新虚拟机源码并重启资源服务后，直接在联网电脑浏览器打开公网 HTTPS 根地址（或 `/pc.html`），无需 ESP32。`/health` 保持 JSON，旧非浏览器根地址探测兼容。工作台可进入资源和远程推理页面，分别输入现有只读及独立推理令牌；不在 URL 或磁盘保存令牌。`FluxScope-PC.exe` 为便携连接管理器，保存非敏感服务器地址，检测服务，优先使用 Windows Edge 应用窗口打开同一工作台，缺少 Edge 时使用默认浏览器；不内置另一套推理引擎。它使用独立 pc-manifest.json 更新，旧两个 EXE 继续读取原 manifest.json。PC 必须自身联网；云端计算权限及模型限制不变。无需重新烧录。

### 浏览器模型资源
资源服务管理器先停止服务，再选择「准备浏览器模型」，使用现有推理 Python 环境生成兼容 GRU 的 `.flux.json` 缓存。仅用户明确确认可信旧 checkpoint 时才允许旧式 pickle 读取；公网请求绝不触发转换。重启资源服务后，兼容权重增加浏览器模型下载项，原始 PT、配置、归一化参数及原始资源 ID 保留。生成文件按处理数据（已归一化）使用，不猜测 scaler 语义；非兼容模型使用云端推理或专业版。已登记的 `.flux.json` 也可通过此流程生成兼容下载项。浏览器模型缓存不是替代原训练权重。云端推理从设备首页「开始云端推理」进入，使用独立推理令牌，不下载模型。

### 云端全量结果与统一观测台
新版网关在原有预览结果之外提供经过双令牌授权的 `full` 操作，只允许读取已完成/已停止且属于当前网关任务的逐点结果，每页最多 2048 点、4 MiB，不暴露服务器本地路径或控制令牌。完成后自动分批下载所有预测、真值、输入、时间、评分标记和性能数据，核对点数与连续性，再一次性登记浏览器运行档案并打开原 FluxScope 观测台。服务器全量指标不重新计算。旧网关仍显示预览。下载或浏览器存储失败时保留预览与重试入口，原任务不用重跑。联网 PC 与 ESP32 使用同一套观测台；不同浏览器来源的本地档案分别保存，服务器完整原件不变。传输速度和浏览器大容量存储需实机验证。

### 云端本地文件输入与紧凑结果恢复
云端推理观测台可选择已按训练方式处理的 CSV（UTF-8、逗号分隔）或 Parquet，最大 8 MiB，输入列名匹配模型。填写真值列（可空）、真值倍率及时间列/采样间隔，明确确认上传及服务器保留；模型/权重仍仅限已登记可信内置结构。分块上传双令牌鉴权，重复块校验，不重复启动任务，服务器使用独立 library/hub_uploads 文件，不登记进公开资源目录。容量 128 MiB/128 份，管理员应按需归档已完成任务输入；不自动删除复现所需文件。全量结果采用无损紧凑数组及原有 HTTP gzip，不降低精度；USB 512 点分块，遇持续瞬态错误缩小至 128 点，PC 2048 点。已验证结果块独立存入浏览器 IndexedDB；本页重试或重新进入页面均可从检查点继续（浏览器存储不足则回退到本页缓存），完成后清理临时块；令牌不写入 URL。电脑有网时可通过直连云端推理链接继续同一个任务。状态/结果/上传块可有限重试；启动和取消不自动重放。真实 USB 性能仍需现场验证。

### 可靠性复核
新创建的云端任务使用与客户端任务编号对应的持久运行目录；资源网关重启后可以恢复已完成任务，同一编号不同任务参数拒绝重复提交。旧版本已完成但未持久绑定编号的任务不自动迁移；可从虚拟机档案取原结果。结果页与缓存增加版本标记，防止变化后混用。结果分块每次最多一次自动重试，且每个重试阶段有时间预算，后续再降级分块；使用指数退避与随机抖动。实际网络吞吐量未由模拟测试证明。真实硬件发布验收需测 Wi-Fi 丢包、USB 拔插、长时间循环、低内存、Windows 多浏览器及公网重连；测试报告区分模拟与实机。

### Reliability review: release gates
Validate unchanged and changed result versions separately on resumed transfers, including 13788 points, 429/504, page navigation and local upload. A version change invalidates both memory and disk checkpoints. Plot toggles must not unlock ongoing transfer controls. Cancel invalidates the old poll generation; direct downloads abort on page exit. Real USB/Wi-Fi throughput, repeated physical disconnect and long-duration soak remain hardware acceptance tests, not implied by CI. Avoid increasing concurrency or changing numeric precision without measurements.

### Single-token inference and result reuse
Save the HTTPS origin on ESP32; read token may be blank for compute-only use. `compute_only:true` on POST /api/jobs is authorized by the independently revocable compute token. Catalog action returns selection metadata only; regular GET resource and blob authorization is unchanged. The compute token may be remembered in sessionStorage for the current tab, bound to the server origin, and cleared explicitly. Never persist it in project files or a URL. After inference choose fast sampled view (automatic or requested stride, capped at about 1200 points) or full view. Sample records have separate IDs, original row numbers and full-server statistics; CSV is explicitly marked as sampled. Full results are cached by job/result version/server and can be reopened or downloaded as JSON from browser storage without re-transfer. Previous archives remain accessible under Run History. Proxy responses use connection close and release async request before closing session; transient retry no longer treats a missing status response as proof of permanent busy. Verify real USB hardware separately.

The shared studio also lists locally saved cloud runs in a dedicated selector; full and sample entries are distinguishable. Tests exercise reopening a complete run without another full request and a 7296-point single-token sampled workflow. A saved token is never sent to a differently configured ESP32 upstream when the expected-server header is present.
