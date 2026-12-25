# FluxScope Hub · 虚拟机快速部署

固件V1.2.27跨端布局与云资源卡片优化的状态、验证范围和更新说明见[当前检查点](docs/V1.2.27-CHECKPOINT.md)。未变EXE无需重复下载。

ESP32 V1.2.22集中修复启动依赖、SOH权重名称、队列失败策略、查询初始化、SD空选和跨页面令牌保存六类问题，见[集中修复与验收](docs/V1.2.22-ACCEPTANCE_CN.md)及[检查点](docs/V1.2.22-CHECKPOINT.md)。新镜像实体OTA须在用户同步云端后单独验证。V1.2.21已完成真实OTA及本轮实板测试，详细证据与发现的问题见[实板记录](docs/LIVE_ACCEPTANCE_V1.2.21_CN.md)。

ESP32 V1.2.21已正式发布；实板审计修复、目录有界快照及服务器同步步骤见[版本检查点](docs/V1.2.21-CHECKPOINT.md)。板上安装和OTA测试需在用户同步镜像后执行。

Windows云端停止任务时的control.json访问冲突已补充修复，使用既有独立源码更新通道；无需重新下载未变的EXE或复制SD资源。根因、测试和更新顺序见[控制文件并发修复](docs/WINDOWS_CONTROL_IO_CN.md)。

ESP32 V1.2.20的SD弹窗导航竞态、OTA网页准备优化、测试与Android Clash热点说明见 [版本检查点](docs/V1.2.20-CHECKPOINT.md)。

2026-12-23的实际板卡完整流程审计及已发现问题见[实板验收记录](docs/LIVE_ACCEPTANCE_V1.2.20_CN.md)；进行中的记录不代表全项目已经验收通过。

独立固件V1.2.19的SD目录长时间读取修复见 [实板复现与验收说明](docs/SD_DIRECTORY_FIX_CN.md)；V1.2.18的云端/SD资源分类、服务器更新和旧卡目录补丁见 [资源库说明](docs/RESOURCE_LIBRARY_CN.md)。UI通用维护流程见 [变更流程](docs/UI_CHANGE_WORKFLOW_CN.md)。管理器V1.2.6、PC和烧录器V1.2.3保持原版本。

**设计与长期维护：** [通用设计总入口](docs/DESIGN_GUIDE_CN.md) · [设计、变更与验收流程](docs/UI_CHANGE_WORKFLOW_CN.md) · [日常经验索引](docs/DESIGN_KNOWLEDGE_CN.md)。适用于界面、服务、工具和设备协同；新项目复用方法与模板，再填写自己的用户、契约、平台及验收要求。

**新用户 / 第三方模型接入：** [中文图文使用手册](docs/USER_GUIDE_CN.md) · [AI 通用资源准备提示词](docs/AI_ASSET_PREPARATION_PROMPT.md) · [可导入示例](docs/examples/README.md)。

新电脑可以从管理器的“首次部署 / 网络设置”开始：下载源码、准备独立 CPU 环境、下载并验证 Tailscale、登录及配置 IP/端口。详见 [首次部署指南](docs/FIRST_RUN_SETUP.md)。

当前首选：Windows VM 运行 `FluxScope-Manager.exe` 管理服务、更新、缓存与 Funnel；也可使用 `START_VM.cmd`。Tailscale Funnel 提供经过读取令牌认证的资源 API，无 Docker、无自购域名。资源接口只读；独立推理令牌可选择性开启受限远程 CPU 推理，仅运行本机登记的可信资源。默认未启用远程推理。

管理器窗口可随时关闭，后台服务继续运行；重新打开后可查看状态并统一停止。操作、更新与恢复说明见 [管理器服务生命周期](docs/MANAGER_SERVICE_LIFECYCLE.md)。

**[三端部署及快速验收](docs/VM_DEPLOY.md)**。原有本地推理方式不变。以下是原集成工程说明；原独立 Cloud 服务为可选，不是 VM 模式的必要组件。

# FluxScope Hub · ESP32-S3 便携科研终端

以下保留原集成开发背景和历史验收记录；当前软件构建、签名及发布状态以组件Release和对应Actions为准，不能把历史缺口当成当前结论。真实硬件与现场环境仍需实机验收。原 `jimjury/FluxScope` 不修改。来源是用户提供的 SOC_View.zip 里的真实 FluxScope 本地/浏览器代码（保留其推理内核），并增加 ESP32 设备服务、混合资源选择、独立云端资源管理及测试。

**硬件资料：** [ESP32-S3 HW-678A（N16R8）板型、引脚及焊桥说明](docs/hardware/README.md) · [3.3V SD 模块接线流程](docs/hardware/sd-module/3v3/README.md) · [保留的 5V 方案与模块对照](docs/hardware/sd-module/README.md)。

## 使用架构

- ESP32-S3 N16R8: USB 虚拟网卡、DHCP、设备网页、Wi-Fi STA、GPIO48 WS2812、指定 HTTPS 服务器资源代理。仅代理资源目录和 SHA256 文件下载；不默认接管电脑互联网，不运行模型；实验资源可按用户选择存放于外置 SD，内部 Flash 不留资源副本。
- 浏览器模式: ESP32 Flash 内置 FluxScope 静态站，Web Worker 在电脑运行兼容 `.flux.json` GRU，记录在当前浏览器。可从设备云资源页下载文件，再导入。任意 `.pt` 不能直接在浏览器执行。
- 专业模式: 电脑运行原有 FluxScope Python 服务，使用本地 Python/Conda 和 CPU/GPU；独立选择本地/云端数据、模型、权重。通过 ESP32 的 HTTP 代理下载资源至电脑，校验后本地推理，记录写 runtime/runs。电脑不需要独立联网即可通过设备获取资源，但需要已安装并兼容的 Python 及模型依赖。
- Cloud: 可选 FastAPI + 内容寻址文件库；默认使用 VM 只读资源服务，不需要另外部署 Cloud。两者都不执行远程模型推理。

## 文件结构

- firmware/：ESP-IDF 5.5.x 工程、16 MB Flash 分区、NCM/RNDIS 构建配置、设备网络及 RGB/HTTP 源码。
- web/portal/：管理首页、网络设置、云端资源下载页，中文 Taste 风格，全部静态资源本地化。
- runtime/：从上传包复用的 FluxScope 专业版及浏览器版；添加 `app/hub.py`、`web/hub-ui.js`、`site/device-ui.js`。
- cloud/：资源 API、管理界面、ZIP/单项登记、Docker Compose；读令牌与管理员令牌分离。
- tools/：静态网页打包、原实验资源安全导入、固件构建。
- tests/、reports/：真实数据测试及浏览器检查记录。
- .github/workflows/firmware.yml：自动构建两种 USB 固件候选产物。

## 1. 构建及烧录（尚未在实际硬件验证）

正式BIN由受控Actions构建并通过签名和下载门禁后发布；源码包不能直接交给Flash Download Tool。使用现有 ESP-IDF 5.5.x 命令提示符，进入源码目录运行 `FLASH_BUILD.cmd rndis`（Windows 10 候选）或 `FLASH_BUILD.cmd ncm`（NCM 候选）。Linux/GitHub Actions 使用 `bash tools/build_firmware.sh ncm`。构建成功才生成 `firmware/build-<profile>/FluxScope-Hub-<profile>.bin`；按 IDF 实际 flash_args 合并，合并 bin 烧录地址 0x0。请保留原固件备份，确认芯片、16 MB Flash 和 8 MB PSRAM。初次烧录可使用 COM 口，COM 号以设备管理器实际识别为准。使用 USB 丝印口访问，确保原生 OTG 焊盘符合板厂说明。不可保证 Windows 10 的 RNDIS 驱动即插即用；NCM/RNDIS 都需要枚举与 DHCP 实机验证，不能混为一套万能固件。

烧录后目标地址 `http://192.168.10.1`；关闭网页后仍可访问。设备提供两大入口：网络管理、FluxScope。USB 插入不自动启动浏览器或执行电脑程序；用户可将固定地址收藏。若电脑网段冲突，须修改 USB 网段并同步代理固定地址。MSC 虚拟 U 盘及备用热点暂未实现。

## 2. 本地专业版

原始数据、模型、权重没有打包进公开源码。保留你自己的 SOC_View.zip，**拖到 IMPORT_LOCAL.cmd**（程序停止时运行），自动登记原有 catalog 及引用文件，不覆盖冲突资产。然后双击 START_LOCAL.cmd（也可拖一个现有 Python 解释器到启动器）。Linux: `python tools/import_local_archive.py /path/SOC_View.zip`，`python runtime/main.py serve`。

访问 `http://127.0.0.1:8879/`，或在 ESP32 首页点击本地专业模式链接（本地服务必须已启动）。在现有侧栏中打开「本地 / 云端混合资源」，独立选择三类来源。云端选择前需要完成 ESP32 配网及服务器配置，再刷新云端资源。确认所用权重/模型可信、输入映射及单位、现有 Python 环境后推理。资源解析会建立可追溯混合权重配置；如果另选了与该混合配置不一致的数据，后端阻止启动，重新解析资源即可。原有数据和模型配置仍可独立使用。已下载的缓存可通过本地目录继续使用。

数据需要按模型训练方式预处理；原始曲线可用原有原始数值视图。本地专业模式支持原版的多输入/多输出、环境选择、逐点预测、暂停/继续、历史档案与导出。含结构和权重的格式（如 `.flux.json` 或 TorchScript）并非必须分开实体文件。未经信任的 `.pt`、Python 适配器不执行；不要盲目信任下载资源。原有推理环境不升级、不注入临时依赖。

## 3. 可选独立 Cloud 服务（VM 快速模式不需要）

在自己的云服务器 `cloud/` 下复制 `.env.example` 为 `.env`，使用不同的随机 24+ 字符管理员与只读令牌，勿提交 `.env`。运行 `docker compose up -d --build`。服务仅绑定本机 8000，部署者需要为域名配置 HTTPS 反向代理（例如 Caddy/Nginx），证书由可信 CA 签发，允许所需的文件上传大小及超时。ESP32 仅接受 HTTPS 根地址并验证证书，需要网络可达、正确时钟和 DNS。未提供真实服务器地址、登录授权或证书，因此本次没有在用户服务器上部署。

用管理令牌打开 Cloud 首页，上传原始 SOC_View.zip（默认最大 512 MiB，解包上限 2 GiB），服务只提取 catalog 引用的 library 文件，不执行模型。也支持按声明分别登记新模型、数据、权重，上传可选 scaler、配置及适配器。用**只读令牌**在 ESP32 网络管理页面配置访问地址；不会把管理员令牌写入 ESP32。资源按 SHA256 传输，电脑端校验文件完整性并缓存。Cloud ZIP 导入和八种组合已测试；后续新增单项登记接口只完成静态检查，仍需集成验收。正式部署应设置速率、磁盘配额、备份和令牌轮换。普通 USB HTTP 管理仅允许该接口访问，不是对公网公开的控制界面；NVS 明文配置、设备物理访问控制及安全启动仍需后续加强。

## 4. GitHub 发布

独立仓库 https://github.com/jimjury/FluxScope-Hub ，仅发布源码、示例和脱敏验收报告。真实实验 ZIP、导入后的资源目录、私有令牌及运行档案不要提交。原 FluxScope 仓库保持不变。GitHub Actions 构建成功后可下载固件 artifact；以 Actions 实际结果为准。

## 5. 验收结果和边界

`reports/vm_share.json`：使用真实 SOC_View.zip 测试 VM 只读服务；登记 9 个模型、756 项权重配置、116 个数据条目；无授权请求 401，管理写请求 405，未知文件 404，样本下载 SHA256 一致。未实际验证 Tailscale 公网接入、Windows USB 或 ESP32。

`reports/real_archive.json`：从用户 ZIP 登记 9 个模型、756 项权重配置、116 个数据条目（415 个独立 .pt 文件）；8 种来源组合各以同一真实 GRU / Panasonic 25℃ HWFET 64点（原 warmup=31）执行独立 CPU worker，预测最大差值为 0，全部通过。模拟设备代理使用真实 HTTP 云端接口；未授权读取返回 401。不是全部 415 个 checkpoint 重新推理，也不是硬件 Wi-Fi/USB 验证。`reports/ui_smoke.json`：本容器 Playwright 默认浏览器缺失，系统 Chromium 访问本地服务器被管理员策略拦截，因此界面运行测试 BLOCKED，未声称视觉验收通过。Node JS 语法、Python 编译、资源打包已检查。构建、USB、RGB 实机、HTTPS 到真实云端、驱动兼容和跨屏幕仍待验收。不能承诺只烧录就可完成专业模式和云端部署。

安全/科学约束：用户原始 ZIP 不改动；资源不得进入公开仓库；禁止重新拟合测试 scaler、裁剪预测、悄悄填补缺失值、伪造指标；原生测试隔离新进程，限制线程，一次失败即停止、不向用户原训练环境加装临时包。上述原始报告中的能力边界只对应当时构建。当前签名OTA和可选云端推理已有专门指南与发布门禁；MSC及跨电脑统一自动启动仍不在本次资源目录更新范围。

## 参考来源

- https://github.com/jimjury/FluxScope （用户原项目）
- https://github.com/Leonxlnx/taste-skill （界面设计原则，适配科研应用，未跑完整 gate）
- https://github.com/espressif/esp-idf/tree/v5.5.3/examples/peripherals/usb/device/tusb_ncm （官方 USB 模式参考）
- https://github.com/MQM-M/esp32s3-usb-ncm-router （USB esp_netif 路由参考，保留源码标注）

## 电脑直接访问（无需 ESP32）
在联网电脑浏览器打开资源服务的公网 HTTPS 根地址或 `/pc.html`。也可从正式发布下载 `FluxScope-PC.exe`，输入该地址并打开独立应用窗口。资源与云端推理沿用原有令牌与模型支持范围。先更新服务器源码并重启资源服务，旧 ESP32 使用方式保留。

## 整套发布基线 V1.2.2（历史，独立组件版本见上方说明）
本次补丁修复设备健康中心长提交号溢出、备用 USB 入口按钮间距与卡片留白，并增加多视口浏览器几何回归。V1.2.1 的设备诊断、服务器节点、USB 备用入口及可选签名 OTA 能力保持不变。请查看 [OTA 与验收说明](docs/OTA_SETUP_CN.md) 及 [V1.2.2 开发检查点](docs/V1.2.2-CHECKPOINT.md)。

## SD 卡资源与结果保存（ESP32 V1.2.11）

支持用户的 2GB Micro SD 卡（FAT16/FAT32）及六线 SPI 模块。电脑准备资源并复制到卡后，在设备观测台点击「SD 卡资源」，选择并加载数据和兼容 `.flux.json` 权重，在原观测台推理。结果可明确点击「保存结果到 SD 卡」写入独立 ZIP 档案；取卡前点击「弹出 SD 卡」。首次需要更新固件，只有模块接线不会自动增加此功能。

[接线、准备资源、使用与限制](docs/SD_CARD_GUIDE_CN.md) · [模块原图](docs/hardware/sd-module/README.md)。软件构建、自动回归和发布校验由流水线执行，真实板卡单独验收；当前状态见 [V1.2.11 检查点](docs/V1.2.11-CHECKPOINT.md)。

## ESP32 V1.2.12 网络与手机使用

Wi-Fi名称/扫描、校园网页认证、手机紧凑布局及返回导航说明见 [校园认证指南](docs/CAMPUS_WIFI_CN.md) 和 [版本检查点](docs/V1.2.12-CHECKPOINT.md)。认证通道需用户手动开启且最多10分钟，学校专用客户端与企业认证不作通用兼容承诺。


SOC/SOH任务、私有资源导入、SD合并、实验工具及本次组件更新步骤见 [SOC / SOH 与实验工具](docs/SOC_SOH_TASKS_CN.md)。默认入口保持SOC；私有科研数据与权重不随公开源码发布。
