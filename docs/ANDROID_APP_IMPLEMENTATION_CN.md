# Android App 实施记录

日期：2027-01-01。来源：规划提交 `fc49d8395e9d123c380391727e85745508721fb7`，其 main 基线 `720685cdc2ce3b3e126c10d2c8349cf4c39890a7`。独立分支 `android/implementation-20261231`。用户当前明确授权实施，先模拟器开发、之后安装验收；并明确要求研究和使用 GitHub 云端模拟。原规划阶段“仅文档、不构建 APK”的限制已由本次实施授权替代，正式候选/发布门禁仍保留。

## 已实现范围与关联影响

新增 `android/` 原生 Kotlin/Compose 工程和独立云端预览工作流。设备发现、登录、来源/身份、Keystore 凭据、服务器配对、WebView profile、系统文件和生命周期接入在原生层实现；科学工作区仍使用原设备/服务器网页。未修改固件、共享科研页面、服务协议、Manager/PC/Flasher 版本或稳定发布指针。

实际契约已从固件 `mobile_access.c`、服务器 `access_registry.py`、网页 `access.js` 及资源/推理客户端核对。公开 mobile state 只用于候选识别；登录后读取完整 12 位设备 ID，同名/同址不可代替身份。首次设密仍限定设备 AP。POST 关闭自动网络重试和重定向；待批准申请加密落盘，未知提交先提示管理员核对，不自动创建第二份申请。旧异步连接使用操作代次失效。

设备、服务器各有独立 WebView profile；未提供能力时阻止进入，不清空所有用户档案。资源和推理凭据分开 AES-GCM/Android Keystore 保护，备份及设备迁移均排除私有存储。凭据仅在用户选定的可信 HTTPS 服务器原页面按原表单交接一次；不交给 HTTP 设备或任意外链，不新增管理员接口。

文件桥按精确来源、主框架、版本、nonce、消息长度和顺序校验；不使用通用 `addJavascriptInterface`。单个导出限 128 MiB、32 KiB 分块，背压 ACK；原名受限保留，缓存空间前置检查；系统取消不成功，实际写入后读回字节数与 SHA256 一致才报告保存。未提供新格式或改变科研值。

## 已执行软件检查与首次失败闭环

- `testDebugUnitTest lintDebug assembleDebug assembleDebugAndroidTest` 本机成功；最新单元测试共 38 项，0 失败。覆盖精确来源/QR、同址不同身份键、迟到代次、分块导出字节/SHA/截断/乱序、真实 HTTP 登录 Cookie 传递、完整 ID 不匹配拒绝、非 AP 首设不发密码、重定向拒绝、丢失回复不重发 POST、超大响应拒绝、错误不回显输入、关闭探测连接后的登录，以及合成 HTTPS 服务器的配对范围、明确永久期限/缺失期限拒绝、仅资源不产生推理授权、待批不产生令牌和无效邀请不发请求。新增 DNS 全部地址校验、公共/混合/IPv6/空解析拒绝、CSP 精确来源/原策略叠加及带 charset 的 CSV MIME 保留检查；HTTPS 测试实际断言 ALPN HTTP/2，并验证“待批→获批”同连接连续调用；响应流覆盖 byte[] 分块、EOF 不提前关闭、关闭幂等、超界和取消。测试 CA 仅存在于 JVM 测试客户端，未放宽应用 TLS。
- 首次新协议测试使用 IP 配置自定义 DNS，OkHttp 对 IP 不查 DNS，导致连接测试地址失败。测试改为严格允许的合成 FluxScope `.local` 主机并仅在测试客户端解析到 loopback；未放宽生产地址或 TLS。
- 首次 lint 检出本机 SDK Windows 冒号未转义，修复不入库的路径生成；同时修复新版系统备份排除、WebView 能力守卫和导出旧回调问题。未以禁用 lint 规避失败。
- 最新第十三轮：38 项 JVM、Lint、两 APK 构建及 Android 15 的 7 项集成仪器测试全部通过，0 失败/跳过。覆盖 Keystore、原生导航、系统 WebView 能力/独立 profile、受限设备网络、原版科学工作区、系统文件真实读写及 renderer 恢复。仅为下述公开夹具范围的软件证据，22 族完整验收仍未关闭。
- 本地 Windows 未有可用虚拟化加速；软件模拟器启动未成功，未安装驱动、未修改 Windows 功能。用户提出改用 GitHub 云端模拟器，独立 Actions 按官方 KVM 方法运行；具体运行结果继续追加，不把工作流文件存在当作测试成功。

## 主要未关闭项

S3 动态局域网 HTTP 尚未完整关闭。此前直接放开配置被自动审批拒绝，随后提交具体方案，用户明确回复“允许按方案验证受限设备 HTTP”。本分支实施设备限定 GET 加载、数字 IPv4 工作区、私有 DNS 检查与追加 CSP；B 端严格 HTTPS。双端口夹具验证页面/Worker 的直接和重定向跨来源请求，结果须以实际云端执行为准；mDNS 工作区暂保持关闭，不能宣称三种近场拓扑都已通过。范围和原因见 [网络决策记录](design-records/2026-12-31-android-lan-http-decision.md)。

S1/S4 已有真实系统 WebView 的 Worker/WASM/Canvas/IndexedDB 及同源不同 profile 的 localStorage/IndexedDB 隔离、重开持久化证据。原生登录和完整身份读取已在第七轮服务日志证实通过，第十二轮已执行原 staged 工作区进入、代表性 SOH CNN 18 点独立预期、真实 SAF/Blob 保存与重新导入、主动终止 renderer 后明确重开和原档案留存；这些只覆盖公开合成夹具，不能代替真实设备/全部模型验收。原生档案当前是隔离工作区入口，尚无跨设备原生汇总。二维码相机、手机热点、NSD 实网、厂商系统、真实云端批准/撤销、ESP32/SD/OTA及长期性能均未验收。未获 UI 审阅和正式版本/签名确认，不合并 main、不发布正式 APK。

## AND 验收矩阵当前状态

“部分”指已有实现/自动化片段，绝不等同整族验收通过；本表 22 族全部尚未完整关闭。

| ID | 当前证据 | 状态/剩余 |
|---|---|---|
| AND-01 | APK、测试 APK 构建及 Android 15 模拟器安装/启动成功 | 部分；升级/重开和实体安装待验 |
| AND-02 | QR/密码规则及非 AP 不提交单测 | 部分；相机、AP、过期/USB 权限待实网 |
| AND-03 | NSD 有界实现、手输与身份核对 | 受 S3 限制；同机热点/同网未通过 |
| AND-04 | 代次失效及 POST 不自动重发单测 | 部分；UI 取消和迟到网络待仪器测试 |
| AND-05 | 申请/未知/待领取加密保存与显式检查 | 部分；真实批准及领取未知待服务测试 |
| AND-06 | 两 scope 与期限独立、本地状态不冒充服务端授权 | 部分；暂停/封禁/重授待服务验收 |
| AND-07 | 身份键和完整 ID 拒绝单测、真实 profile 仪器用例 | 部分；Cookie/缓存/所有业务档案隔离待执行 |
| AND-08 | 原模型/数据登记、SOH 多段选择已在系统 WebView 执行 | 部分；真实 SD/全部模型类型待验 |
| AND-09 | 原 CNN Worker 得到分组 1/3 共 18 点，独立预期均为 80 | 部分；完成态图表已验，其他模型和预处理仍待验 |
| AND-10 | 本地暂停/renderer 中断处理、退出不发服务器取消 | 部分；本地/远程运行状态待验证 |
| AND-11 | SD 使用原设备页面 | 未验证实卡状态机 |
| AND-12 | 回放沿原工作区 | 未验证四档与完整结果回放 |
| AND-13 | 原资源/档案界面入口 | 未验证原集合行为；无原生汇总目录 |
| AND-14 | 实际 DocumentsUI 保存/取消、两种链接原名及 113,914 字节/SHA 回读通过 | 部分；实际 CSV 再导入通过，其他提供方/分享待验 |
| AND-15 | 原档案导入路径保留 | 未验证旧档案实际迁移 |
| AND-16 | 原生返回、输入取消、配置变化保留 WebView 实现 | 部分；真实返回/横竖屏待执行 |
| AND-17 | Compose dp/sp、系统输入与安全区 | 未验证实际大字/缩放/TalkBack |
| AND-18 | 实际终止 renderer、显示中断、明确重开并读取原 18 点记录通过 | 部分；真实低内存/整个 App 进程回收待验 |
| AND-19 | 来源/恶意 QR/重定向/响应边界单测，TLS 不绕过 | 部分；S3 与真实桥/跳转负面用例待关闭 |
| AND-20 | 原设备健康页入口 | 未验证 App 下 OTA 观察/恢复 |
| AND-21 | 响应/文件/扫描有界 | 未实测 Android 冷暖启动及 30 分钟性能 |
| AND-22 | 独立开发包与 Actions 产物/SHA 配置 | 部分；正式签名、升级、发布门禁未实施 |

## 本次研究与采纳依据

查阅日期均为 2026-12-31。沿用原 [R1–14 研究](design-records/2026-12-31-android-app-plan.md)，以下只补实施需要，不复制总约束。

| 官方/项目来源 | 采纳与边界 |
|---|---|
| [Android 局域网权限](https://developer.android.com/privacy-and-security/local-network-permission) | target37 在适用系统显式申请局域网权限，拒绝保留恢复入口；不申请定位来代替 |
| [WebKit 版本](https://developer.android.com/jetpack/androidx/releases/webkit)、[WebViewCompat](https://developer.android.com/reference/androidx/webkit/WebViewCompat) | 每项能力运行时检查；profile 先于页面加载，不按系统版本假定可用 |
| [AGP9.4](https://developer.android.com/build/releases/agp-9-4-0-release-notes)、[CompileSdkSpec](https://developer.android.com/reference/tools/gradle-api/9.4/com/android/build/api/dsl/CompileSdkSpec) | AGP 内置 Kotlin、次要 API 编译版本；本机依赖元数据验证最低 compile 要求 |
| [系统 Wi-Fi 添加流程](https://developer.android.com/develop/connectivity/wifi/wifi-save-network-passpoint-config) | 扫码后经 Android 系统确认，不默默改路由，不把离开系统设置当设备已登录 |
| [GitHub Linux Android 硬件加速](https://github.blog/changelog/2024-04-02-github-actions-hardware-accelerated-android-virtualization-now-available/)、[Emulator Runner](https://github.com/ReactiveCircus/android-emulator-runner) | 临时 Ubuntu/KVM 云端运行真实 Android，不改用户 Windows；只授予临时运行器当前用户 KVM 访问；不能连接本地板卡或替代厂商手机 |
| [Android 模拟器加速](https://developer.android.com/studio/run/emulator-acceleration) | 软件启动失败保留为环境限制，不隐式安装驱动或重启主机 |

## 云端运行记录

- [首轮 52978465762](https://github.com/jimjury/FluxScope-Hub/actions/runs/52978465762)：提交 `44f22c166dd2c8da3b291637cef2cffb50f61133`；运行器/JDK/检出成功，SDK 安装 Action 默认请求已被官方移除的旧 `tools` 包而失败，应用和模拟器阶段未执行。修正为显式只安装 `platform-tools`，不用重跑同一失败配置碰运气。
- [第二轮 52978699372](https://github.com/jimjury/FluxScope-Hub/actions/runs/52978699372)：提交 `8243d7cb51cfb508d237fd014f8a00958d4f6c18`；Ubuntu/KVM、构建、13 项单元、lint、APK 安装成功；Android 15 / 系统 WebView `124.0.6367.219`。原生导航/取消/非法地址用例通过；WebView 能力用例超时，尚不能判为引擎不支持。测试原先创建了未挂到可见 Activity 的 WebView，改为真实 Activity 挂载并增加 Worker 定向超时；不延长总等待掩盖问题。应用私有截图随测试清理丢失，改用 AGP `additionalTestOutputDir` 并归档 host additional output。失败证据和原 APK 保留于该运行 Artifacts。
- 第三轮准备：除上述修复，增加原生登录→原版 staged 观察台真实加载、Keystore 功能测试；模拟接口在云端仅监听 loopback，经模拟器标准 `10.0.2.2` 访问。本机已校验夹具的未登录拒绝、错误密码拒绝、登录 Cookie、完整身份与原网页分发。新增服务器网页码确认，修复页面间授权交接和旧文件选择回调隔离；本机重新完成 13 项单元、lint、两 APK 构建，云端结果待执行。
- [第三轮 52980571264](https://github.com/jimjury/FluxScope-Hub/actions/runs/52980571264)：提交 `6d1f7c3a145345ba2952c6a85c8412c49596625a`；4 项仪器测试中 3 通过、1 失败。Keystore 读写/无明文、原生导航、真实 Worker/WASM/Canvas/IndexedDB 和多 profile 隔离/重开均通过，后者用时 3.877 秒，确认上轮超时与测试未挂载可见 Activity 有关。六张原生截图通过 AGP additional output 成功归档。原工作区集成已探测设备并进入密码表单，但登录后未观察到就绪；增加安全的实际连接状态、独立 Cookie 回调和合成服务请求阶段诊断，未直接猜测或增加等待值。
- 第四轮准备：合并上述定向诊断、最新 19 项单元边界与 APK 内构建提交标识/签名校验；修正原生默认紫色容器为已确认蓝灰，并复用现有波形标识。开发包清楚说明当前设备 HTTP 入口限制，不把可发现等同于已支持动态 IP 登录。
- [第四轮 52982650990](https://github.com/jimjury/FluxScope-Hub/actions/runs/52982650990)：提交 `989607f32f27faefd1f7393c107e1a0e6e1f77e0`；19 项单元、lint、构建、APK 签名校验通过；5 项仪器中 4 通过、1 原登录集成失败。独立 profile Cookie 写入/读取在未创建工作区前通过（1.079 秒），排除 Cookie 能力缺失。失败截图显示密码键盘与滚动遮住登录按钮；实际服务日志仅有两次 state GET、没有 login POST，状态保持 LoginRequired。修复 IME 完成键提交/收起键盘、输入时隐藏底部导航；自动化改为 IME 提交和真实可见按钮点击，不放宽成功断言。
- 第五轮准备：同时验证进入工作区前的身份/会话预检，原版观察台加载、会话失效后阻止重进、滚动可见登录按钮后重登。仍使用公开合成设备，不能记为物理板卡通过。
- 预览截图、真实系统 WebView 和最终产物继续按后续运行补齐；工作流成功与功能验收分别记录。

### 后续连接与网络验证

- [第五轮 52984328927](https://github.com/jimjury/FluxScope-Hub/actions/runs/52984328927)：IME 已触发真正登录调用，但报连接断流，服务仍未收到 POST；其余四项仪器通过。新增 HTTP/1.0 关闭探测连接再登录的 JVM 定向回归，旧实现可复现 SocketException；零空闲连接池后本地 20 项单测、Lint、两 APK 构建通过。
- [第六轮 52987194689](https://github.com/jimjury/FluxScope-Hub/actions/runs/52987194689)：Linux 20 项单测中服务器权限领取用例出现 SocketException，模拟器阶段未执行。归档堆栈定位到 HTTP/2 reader/TLS socket，零空闲池有建立连接时被清理的时序风险；恢复标准池，改为 HTTP/1 控制请求明确 `Connection: close`（HTTP/2 仍由标准池管理），保留禁止自动重发写操作；不以重跑失败同配置替代修复。新增原工作区公开 SOH CNN 夹具实际 Worker 推理、18 点/80/分组1与3独立预期，以及 renderer 显式恢复和原档案留存仪器用例，仍待实际运行通过。
- 动态设备适配仅改 Android 文件，未改固件/科学 Worker。GET 不跟随重定向，主文档先复核完整 ID；响应追加 CSP 且保留原策略，Worker 脚本也带连接策略。正文流有上限并在销毁/取消时关闭，不把 128 MiB 资源整体复制到原生堆。网页原 POST 仍走原接口，不加原生通用代理或自动重试。
- 文件后续验证：系统保存 Intent 使用真实导出的 MIME，去除 charset 参数后保留 `text/csv`；Blob ACK 使用官方文档定义的 `onmessage`，不假设注入对象具有 DOM EventTarget 方法。新增 UiAutomator 实际 DocumentsUI 取消/保存用例，独立 Python 构造 113,914 字节 UTF-8 CSV/散列预期，并检查原名和本机记录；已编译，待云端执行，不能记为 S5 完整通过。
- [第七轮 52989075486](https://github.com/jimjury/FluxScope-Hub/actions/runs/52989075486)：提交 `93cb6cea2b428855ebfa361143cdc9bf3dc822bb`，云端 24 项单元、Lint 和构建通过；6 项仪器 4 通过、2 工作区用例失败。原生登录 POST/完整身份 GET 和进入前预检均成功，失败截图仍是原生设备页，JS 查询未找到 WebView；独立边界页未读到脚本状态。2027-01-01 继续：补齐手写 JS 轮询之前的 Compose 测试时钟同步、实际 model 工作区/连接状态和边界页正文现场，并直接验证原生加载器 MIME/正文，以区分视图挂载、传输和脚本策略；不增加总等待或放松成功断言。模型、renderer 恢复、网络边界仍未标通过。
- [第八轮 53065729758](https://github.com/jimjury/FluxScope-Hub/actions/runs/53065729758)：25 项 JVM 测试中两项 HTTPS 权限用例断流，模拟器未执行，证明恢复标准池尚不足以关闭问题。检查拦截器行为后，将固件 HTTP/1 的 `Connection: close` 明确限定为设备 HTTP，不再给 HTTPS 控制请求添加；追加应用拦截器禁止此头的测试、真实 ALPN HTTP/2 断言及“待批→获批”同 TLS 连接连续领取回归。保持系统证书和写请求不重试；不降到 HTTP 或关闭 HTTP/2 来通过测试。
- [第九轮 53066742672](https://github.com/jimjury/FluxScope-Hub/actions/runs/53066742672)：26 项 JVM、Lint 和构建通过，7 项仪器 4 通过/3 失败。原生正文加载器的 MIME/完整 HTML 检查通过；Compose 时钟同步后工作区已真正挂载。实际页面仍有脚本加载/初始化错误，边界文档未完成解析；不再误记为原生登录故障。系统文件用例因持久“最近设备”多出第二个“连接”按钮而在进入前失败，改为选择首个主连接操作。按 [WebResourceResponse](https://developer.android.com/reference/android/webkit/WebResourceResponse) 约定实现全部 read 重载并让 WebView 最终关闭响应流，新增两项定向回归，页面调试仅在 DEBUG 收集有界脚本/策略摘要、不上传或写 console；修正是否有效仍待下一轮系统 WebView 验证。
- 文件夹具进一步覆盖真实触摸、连接/未连接 DOM 的两种原下载模式，以及实际系统 OpenDocument 选回已保存 CSV、逐字节回读；无文件选择器 stub。独立 Node 语法检查通过。夹具按真实 firmware heartbeat_handler 补会话守卫，未知 API 直接 404，不再用通用成功包冒充支持；静态资源状态单独记录，便于区分夹具与产品错误。
- [第十轮 53068745014](https://github.com/jimjury/FluxScope-Hub/actions/runs/53068745014)：28 项 JVM、Lint/构建通过；7 项仪器 5 通过、2 未完成。受限设备文档/原 staged 工作台启动、同源 Worker/Blob 及真实双端口网络拒绝通过，确认响应流修正有效。原模型已登记，但测试立即点击仍被 `S.importing` 禁用的数据入口；原 runImportBatch 在显示“已登记”后还会异步更新目录/选择，改为等待原按钮重新启用，不改业务状态机。系统窗口的 connected-anchor 原名和取消通过，detached-anchor 原名退化为 Blob UUID 已由实际比较证实；只在精确主来源补捕获 HTMLAnchorElement.click 的下载元数据，保留原方法与事件行为。独立桌面有/无 CSP 下两种链接原名捕获通过，Android 保存/回读仍待下一轮。

- GET 原协议关联复核：原 cloud-client.js 的目录查询依赖 `X-Flux-Server`。设备适配现保留同一选中来源的端到端请求头（含节点绑定、Range），重新生成 Cookie/Origin/传输头，拒绝全部 3xx，保留 206/Content-Range/有效 Content-Length 和原 4xx/5xx 正文。未将原生 B 端凭据注入设备 HTTP。2027-01-01 本机 31 项 JVM、Lint、两 APK 构建及夹具 JS 语法通过；新增真实 WebView 的合成节点头/206/429 断言，云端执行前不记为通过。

- [第十一轮 53070519664](https://github.com/jimjury/FluxScope-Hub/actions/runs/53070519664)：28 项 JVM、Lint/构建通过；7 项仪器 5 通过、2 后续步骤未完成。原 staged 模型/数据异步登记后，实际原 CNN Worker 完成选定 1/3 分组的 18 个点，均符合独立预期 80；尚需等待完成态 UI 后再验截图。系统 DocumentsUI 取消、connected/detached 原名、改名保存和 113,914 字节/SHA256 回读通过。导入停在灰色 CSV 文件项，查证 Android MIME 表将 .csv 映射为 text/comma-separated-values；补齐原网页 MIME 与系统别名、扩展名转换，未知扩展名交原解析器验证，不增加存储权限。重新登录后的等待器将 WebView 尚未创建的空返回误判脚本错误，修正空值等待，renderer 验收仍待执行。后续本机 34 项 JVM、Lint、两 APK 构建通过，下一轮继续真实系统验证。

- [第十二轮 53072221665](https://github.com/jimjury/FluxScope-Hub/actions/runs/53072221665)：34 项 JVM、Lint/构建通过；7 项仪器 6 通过。CSV MIME 适配后真实系统重新选取文件，原 File 输入读回相同字节/原名通过；allowContentAccess 仍为 false，未新增存储权限。原 18 点推理完成态/进度/图表、登录失效与重新进入、主动终止 renderer 后显示中断、明确重开及原 IndexedDB 预测记录留存均通过。剩余协议断言失败：夹具确认节点头及 Range 收到、206/429 均已返回；查阅 Chromium 的 InputStreamReader、AndroidStreamReaderURLLoader 及 WebResourceResponse 实现，拦截流 available() 参与长度计算，响应头会追加而非替换，且请求 Range 会再次 seek。改为已知长度由流提供、去除重复 Content-Length，并在已截取 206 流吸收定位偏移；新增非零/有界/尾部范围的字节断言，待下一轮真实 WebView 验证，不因其他六项通过而忽略此项。

相关依据：[Android MIME 映射](https://android.googlesource.com/platform/frameworks/base/+/HEAD/mime/java-res/android.mime.types)、[Chromium 输入流定位](https://github.com/chromium/chromium/blob/main/components/embedder_support/android/util/input_stream_reader.cc)、[流响应头构造](https://github.com/chromium/chromium/blob/main/components/embedder_support/android/util/android_stream_reader_url_loader.cc)。查阅日期：2027-01-01。

- Range 兼容修复的本机检查：38 项 JVM、Lint、应用/仪器 APK 构建和夹具 JS 语法通过；新增已知长度但 socket.available()=0、非零起点不二次丢字节、有界片段及错误 Content-Range 拒绝回归。云端夹具同时实际请求 0-7、8-15、8-11 和后 8 字节，逐项检查状态、正文、唯一长度、范围及节点回显；尚待运行，未放松原断言。

## 当前可安装预览及最终软件复核（2027-01-01）

[第十三轮 53073801368](https://github.com/jimjury/FluxScope-Hub/actions/runs/53073801368) 已成功结束，源码 `99b1879956195fb336e5746adaf8ba5979ef6b4b`。38 项 JVM、Lint、应用/测试 APK 构建及 7 项 Android 15 仪器测试全通过（0 失败/错误/跳过），系统 WebView 124.0.6367.219；16 张真实截图随同一运行归档。本机重新核对 XML、Lint SARIF、源码提交、APK 字节/SHA，并执行 apksigner 校验通过。

- 原 staged 工作区：真正原生登录/完整身份预检；原模型与数据登记、SOH 多段选择；原 CNN Worker 在分组 1/3 共 18 点均为独立预期 80；完成态/100% 进度与真实轨迹显示。会话过期须重新登录，重入通过。
- 文件：connected/detached Blob 下载均保留原名；真实 DocumentsUI 取消、改名保存；独立 Python 预期的 113,914 个 UTF-8 字节/SHA256 相符；通过真实 OpenDocument 重新选择并由原 File 输入读取相同字节。未开放 WebView 文件/内容访问或新增存储权限。此项覆盖系统 CSV 样本，不能冒充所有档案格式或所有提供方已验。
- 网络：原节点头/Range 传递，206 的起点 0、非零起点、有界片段和尾部范围均核对正文、唯一长度/Content-Range/节点回显；429 原错误状态及 JSON 保留。页面、iframe、脚本、图片、fetch、Worker fetch/importScripts 的跨来源及跳转探针，第二监听端口实际请求数保持 0；同源 Worker/Blob 正常。只证明该数字 IPv4 夹具，不代表全部 S3 拓扑/服务器边界关闭。
- 中断：实际终止当前 WebView renderer，显示中断而非完成；用户明确重开后，原 IndexedDB 中的 18 点/80 记录仍可读取，无需重算。Worker/WASM/Canvas/IndexedDB、同源不同 profile 隔离及重开持久化、Keystore 无明文回归均通过。

交付包为 `com.fluxscope.android.preview`、`0.1.0-preview.1-dev`、开发签名，APK 67,958,232 字节，SHA256 `ee2a27f5d25bcca791ad2fc9098fba808e04bb149a66867f67ed2d10ed0bf459`。从上述 Actions 的 `android-preview-53073801368` 下载应用 APK；测试 APK 不需安装。云端 Artifacts 保留至 2027-01-15，当前本机也保留相同 APK/校验记录及可切换截图浏览页。后续文档提交不改变该 APK 的源码提交标识。

本次达到 P0/P1 可安装开发预览，交给用户安装和界面审阅；没有合并 main 或正式发布。手机自身热点/AP/NSD/DHCP、厂商 WebView/相机、真实 B 端批准/撤销和授权交接、实体 ESP32/SD/OTA、全部模型/预处理、完整档案迁移、其他文件提供方/分享、旋转/整个 App 进程回收、辅助功能与长期性能仍按本矩阵保留未验；跨设备原生档案汇总尚未实现，不能称完整 App 最终验收通过。下一阶段在用户审阅后继续，沿用原规划门禁。

## 用户正式发布授权与准备（2027-01-01）

用户明确要求“合并到主支，并正式发布”，替代此前仅预览分支的发布范围限制。最小范围为 Android 首版 V0.1.0，其他组件及稳定指针不变；不将已披露的未验范围改为通过。正式包改用 com.fluxscope.android、三段数字版本与固定长期证书，Release/R8 保持优化，关闭 WebView 调试；开发包仍隔离。

本机正式构建首次在仪器依赖的 Error Prone 编译期注解发现 javax.lang.model.element.Modifier 缺失；该类型是 JDK 编译模型，不是 Android 运行依赖。仅在 test-proguard-rules.pro 定向处理此注解，并保留正式应用 R8 检查与测试回归，不使用全局 dontwarn 或关闭优化。正式同签名仪器 APK 只可短暂存于非公开草稿并在临时云端执行，成功后先删除测试 APK 才公开正式资产；失败保留草稿。密钥仅本机受限目录，密码由当前 Windows 用户 DPAPI 保护，公开证书指纹入库。

完整生产 APK 测试、发布下载回读结果将在实际执行后追加，不能复用开发 APK 的绿色结果冒充正式包通过。维护流程见 ANDROID_APP_RELEASE_CN.md。

## Android V0.1.0 已合并并正式发布（2027-01-01）

按用户最新明确授权，独立分支已快进合并 main；正式发布源为 `181bc78474f906cbf25c8d2dffbd9114e0acf01f`，资产标签 `android-v0.1.0` 与源码标签 `v0.1.0` 指向同一 main 提交。[正式 Release](https://github.com/jimjury/FluxScope-Hub/releases/tag/android-v0.1.0)为非草稿、非预发布；仅新增 Android 组件，不替换 Hub latest，也未推进 ESP32/Manager/PC/Flasher/服务稳定指针。

[正式签名 APK 验证](https://github.com/jimjury/FluxScope-Hub/actions/runs/53082986863)已成功：实际下载并安装本机长期证书签名的 Release/R8 APK（com.fluxscope.android / V0.1.0 / versionCode 1），核对非调试、源码 SHA 和证书后，执行 38 项 Release JVM、Lint 及 7 项 Android 15 仪器测试，均通过。测试监听器同时证明实际目标为正式包、debuggable=false、源码与版本一致；16 张真实正式包截图随报告归档。临时同签名仪器 APK 在公开前删除，正式公开资产仅为 App APK、版本清单、SHA256SUMS 与中文发布说明。

签名准备中发现 SDK37 的正式 V3 输出使用“V3.0 Signer”而非开发包的“Signer #1”；实际签名与证书均正确。发布解析改为核对唯一签名者和全部证书 SHA256 集合，保留 apksigner 的真实验签成功要求，没有增加 v1、换密钥或绕过校验。正式产品可见文案中保留 IPv4 使用要求，移除内部“验收中”措辞。

正式签名包验收额外拦截了 R8 测试接口移除，以及两处 Kotlin 包内可见基类与重打包子类的非法访问。通过原始 classfile 的 TraceReferences 精确规则及 allowaccessmodification 修复，保持 R8/资源收缩开启；整包 DEX 父类和接口访问错误、测试缺失类引用均归零，再执行正式冷启动与全部仪器测试。失败包始终保留在未公开草稿，没有绕过发布门禁。

公开入口重新下载全部 4 项资产，逐项验证 SHA256，并对公开 APK 再次执行签名校验；APK 3,282,596 字节，SHA256 `291e1fda9bc3a7bfd3e03c3d86d49bfe021727a29895e2b764766208afedc894`，证书 SHA256 `9497cdae3ebc8a69f77dbaf53c2375f04b41294e0523d50fb7eb951016389025`。生产私钥未上传 Git/GitHub/CI，只保存在维护者本机受限目录；密码由 Windows DPAPI 保护，后续更新须沿用此证书并维护可恢复的离线备份。

本次正式发布依据用户对已披露开发预览的进一步发布授权；第 AND-01～22 表中的整族未验项仍按原记录保留。手机热点与厂商环境、真实 B 端、实体 ESP32/SD/OTA 等不因 Release 公开而改记通过；原生汇总等未实现能力也未伪装已实现。正式包与 .preview 并存，私有档案不自动共享，需先导出再迁移。后续仅文档提交不改变本次 APK 的精确源码追溯。

本次云端运行的应用验收步骤 1～9 均通过，但自动发布步骤因按标签读取尚未创建 Git 标签的草稿返回 HTTP 404 而失败，因此工作流整体显示失败。已独立回读并逐项复核正式 APK 的冷启动、空 crash buffer、38 项 JVM、Lint、7 项仪器 XML 与 16 张截图；按固定草稿 ID 删除测试 APK、上传已验证清单/SHA256 后完成公开发布，再从公开入口验签回读。后续发布工作流改用草稿列表核对唯一 ID，并增加最终 DEX 父类/接口访问和测试共享类型检查；该检查已对公开正式 APK 通过。上述后续文档和工具提交不改变正式 APK。
