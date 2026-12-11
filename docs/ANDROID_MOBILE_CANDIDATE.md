# Android 手机候选开发记录

2026-12-11，基于 main f6fec02a903f59cfb986b7243da8e70fd32e2c09。目标：同一 Android 手机开热点并操作 ESP32 网页，B 端继续运行。不做异地设备远程控制或 iOS。本分支为开发候选，不能当成正式发布或真机验收通过。

## 改动和使用流程

固件目标下一 PATCH V1.2.5；三个 EXE 和整套 VERSION 不变。ESP32 内置网页、固件以及必要共享服务源码有变动。原 USB 入口保留；原实验数据、模型、权重、评分、分区和签名更新安全门保持。

设备开启 WPA2 配网热点 FluxScope-设备编号后六位，首次密码 FluxScope-Setup。手机连接后打开 http://192.168.4.1/mobile.html，首次设置 12–63 位可见 ASCII 设备密码并登录。初始热点密码是公开的，仅用于受控场所首次设置；先完成首次配对，再配置服务器。首次注册仅接受设备 AP 接口，不能在普通局域网抢先注册。重启后热点密码为已设置的设备密码；它与上游手机热点密码、推理令牌各自独立。设备仅代理配置的 HTTPS 服务器，不为热点提供普通互联网转发。

登录有速率限制、1 小时 HttpOnly/SameSite 会话、受限 Host/Origin；重启或重新登录使旧会话失效。局域网设备入口为 HTTP，不宣称端到端加密；必须使用可信热点。密码与既有 Wi-Fi 配置一样保存在 NVS，未启用 NVS 加密，不宣称抗物理提取。

设置手机 2.4 GHz 热点信息后，切回手机热点，设备自动连接。设备发布 fluxscope-设备编号后六位.local 名称，并保留实际 IPv4 地址入口。Android 热点主机访问客户端和 mDNS 行为必须实机验证；无法连接时应回到设备 AP 检查配置，不能把软件模拟当作此流程已打通。

服务器历史任务在原推理页加载，要求独立推理令牌，沿用该令牌对远程任务的现有权限。只返回已登记的 RUN_hub 任务和必要元数据，24 项分页；不公开本地路径、任意目录或原始 request.json。旧服务器不支持该接口时反馈错误，并保留原任务编号查询。切后台暂停本地回放，恢复后手动继续；服务端计算不随浏览器停止。

## 兼容与验证边界

优先 Android Chrome 当前稳定版本，使用特性检测，Android 系统版本本身不能证明浏览器能力。登录页检测 fetch/Promise/AbortController/IndexedDB；普通新旧入口继续回归。BLE 暂未启用：网页 BLE 需要 HTTPS 安全上下文与用户操作，不把普通 HTTP 设备页面描述成支持 BLE。

本地隔离 Windows 环境已执行授权历史单元测试、原远程接口单元测试、UI 文案检查、网页打包、Node 语法检查，以及原完整轨迹/版本/抽样浏览器测试。具体最终结果以配套本地验收记录和 CI 为准。新增登录页面浏览器测试模拟设备响应，只验证真实 DOM/触摸布局和重试，不代表 C 固件认证逻辑或真实热点已通过。

手机观测台改为轨迹、指标、输入三个工作区；参数、更多操作与图表工具使用可关闭面板。窄屏聚焦单个输入信号，横屏调整为数值与图表分栏，退出手机布局恢复原桌面控件位置。布局依据、官方参考与测试路径见 ANDROID_MOBILE_UI.md。

2026-12-11 本地原观测台完整浏览器回归已通过，记录 runtime/reports/BROWSER_VALIDATION.json；新增手机工作区及历史授权回归已执行。清除令牌、切换服务器后会丢弃旧历史请求返回值，防止旧任务列表重新出现。新增认证 C 源码在 Linux 主机桩环境的运行验证、NCM/RNDIS 两种实际固件编译曾在前序候选通过；当前提交仍须重新通过全部 CI，前序结果不代替当前提交验收。

仅 USB 可执行的手机密码重置操作退出手机会话，保留 Wi-Fi 和服务器配置。真实 Android 热点与 ESP32 无线链路、USB 烧录/重置、断电/恢复和长期运行仍未验证。候选软件测试完成后可交付用户实机验收；不得把候选当作正式发布，不自动烧录或迁移生产配置。

参考：
- https://developer.chrome.com/docs/web-platform/page-lifecycle-api
- https://developer.chrome.com/docs/capabilities/bluetooth
- https://docs.espressif.com/projects/esp-idf/en/v5.5.1/esp32s3/api-guides/wifi.html
- https://components.espressif.com/components/espressif/mdns/versions/1.9.1/readme
