# 华为云 V1.2.3 交付与验收

## 正式版本与范围

2026-12-31，`huawei-cloud` 已同步主支 `720685cdc2ce3b3e126c10d2c8349cf4c39890a7` 的能力，并正式发布 Huawei 独立 V1.2.3。正式构建源码为 `2ee1ecaee2f4336bdbcd0952e0b35c5b4ec61a44`；文档后续提交不替换此次不可变资产。上一 Huawei 正式版本 V1.2.2 的历史与资产保留。

| 组件 | 本次正式发布 | 同步的主支功能基线 |
|---|---|---|
| Huawei Manager | [V1.2.3](https://github.com/jimjury/FluxScope-Hub/releases/tag/huawei-manager-1.2.3) | Manager V1.2.17 |
| ESP32 Flasher | [V1.2.3](https://github.com/jimjury/FluxScope-Hub/releases/tag/huawei-flasher-1.2.3) | Flasher V1.2.11 |
| PC 工作台 | [V1.2.3](https://github.com/jimjury/FluxScope-Hub/releases/tag/huawei-pc-1.2.3) | PC V1.2.6 |
| 固件、网页、签名 OTA | [V1.2.3](https://github.com/jimjury/FluxScope-Hub/releases/tag/huawei-fw-1.2.3) | Firmware V1.2.43 |
| Huawei 服务源码 | [V1.2.3](https://github.com/jimjury/FluxScope-Hub/releases/tag/huawei-source-1.2.3) | 上述主支提交 |

根 VERSION、runtime 历史协议版本继续为 1.2.2；五个组件使用自己的 V1.2.3 与 Huawei 稳定索引。主支、Hub 稳定索引、Hub latest 旧兼容资产在发布前后核对一致；没有重打包或替换 Hub 正式文件。

## 行为与兼容性

保留 SSH 主机指纹验证、SFTP 导入、私有 CA、独立 systemd 单元、节点配置、受限远程 CPU 推理与独立更新通道。加入主支最新资源浏览、SOC/SOH 观测、项目档案与客户端独立授权能力。授权管理复用共享控件，通过已认证 SSH 调用受限管理入口，状态由服务账号写入，不增加公网管理 API。

服务源码与数据目录独立：网页、执行器与导出源码取自 CODE_ROOT；配置、任务、资源与结果写入 DATA_ROOT。补齐此前遗漏的静态模块及导出入口，回归用可写目录中的同名伪代码验证不会混用。项目档案转发遵循当前 Huawei 推理端口 18879，不连接其他应用默认端口。

部署更新保留数据、配置、CA 和授权状态；回滚前核验访问状态兼容性，有客户端或严格准入时拒绝回到不识别这些规则的旧源码。未启用新授权的旧版可显式回滚，并显示旧协议状态，不能冒充现代服务身份。仅用户显式恢复动作在真实 systemd 启动限流后重置本项目单元，并有界重试一次。

桌面更新修复启动确认回执，真实打包 EXE 与成功弹窗均已测试。首次未配置 SSH 时不连接，授权相关操作按实际前置条件禁用并说明下一步；关闭窗口不因此撤销授权或停止服务。

Huawei OTA 采用独立签名通道，节点 CA 绑定确切镜像来源；固件与配置工具使用相同 Huawei 协议标识。Hub 较高数字版本迁移到 Huawei 须完整 USB 安装，不绕过设备防降级。首次创建的独立 CPU 环境使用验证过的 PyTorch 2.15.0 CPU；已有 ECS 环境不在源码更新时自动升级。

## 验收与证据

[最终候选门禁](https://github.com/jimjury/FluxScope-Hub/actions/runs/52958553389)与[正式发布门禁](https://github.com/jimjury/FluxScope-Hub/actions/runs/52960063214)均通过。正式流水线 17 个任务成功、0 个任务失败；以下测试计数分别来自实际日志，不能相加冒充所有功能或全部现场验收的数量。

| 测试 ID | 实际入口、预期与结果 | 证据 |
|---|---|---|
| HW123-DESKTOP | 151 项 Windows 桌面回归通过；构建三种最终 EXE；管理器/烧录器实际启动确认和成功弹窗通过 | 正式任务 163970563114 |
| HW123-PROTOCOL | 27 项 Huawei 部署、协议、源码分离、项目端口专项通过；校验独立发布及旧迁移入口 | 正式任务 163970456491 |
| HW123-SYSTEMD | 临时 Ubuntu systemd 实际安装→导入→更新→回滚；授权保留、兼容性拒绝、严格策略及失败镜像保留通过 | 正式任务 163970456149 |
| HW123-COMPUTE | 4 项 SOH/适配器测试；真实小样本 CPU GRU 经 Huawei TLS 和两种准入方式运行，暂停/继续/停止、Parquet/轨迹/指标一致、进程杀死与损坏断点恢复通过 | 正式任务 163970456558 |
| HW123-BROWSER | Chromium/Firefox/WebKit 项目流程；资源、SOC/SOH、手机入口、通用轨迹、授权、故障恢复与 UI 文案回归通过 | 正式门禁对应具名任务和步骤 |
| HW123-FIRMWARE | RNDIS/NCM 完整构建，生产 C 主机测试，USB 镜像核验及生产签名 OTA 包生成通过 | 正式门禁 firmware、ota-package、production-c |
| HW123-NATIVE | 本地实际候选 EXE 首次配置、各标签、关闭、标题栏最小化/API 恢复可操作；未配置不发起 SSH；界面源码与正式构建一致 | 本次会话 Windows Computer Use 截图；最终启动/回调另有产物测试 |
| HW123-LAYOUT | 模拟 Android 入口，连接文件导入、CA 保留/清除、保存，320/375/680/768/1024/1440 六宽度几何回归通过 | tests/huawei_network_browser.py、正式 resource-tests |
| HW123-PUBLISH | 正式不可变文件下载后逐个字节校验，才推进五个 Huawei 索引；Hub 发布边界不变 | 正式 publish 任务 163975756075；reports/huawei-v1.2.3-release.json |
| HW123-PUBLIC-DOWNLOAD | 本地从五个正式索引下载全部组件并校验大小/SHA256/提交；三个发布版 EXE 的启动与实际回调通过；真实管理器检测/无需更新流程通过；OTA 生产签名、哈希和独立镜像路由通过 | reports/huawei-v1.2.3-download-receipt.json；本地验收记录/published-verification-normal-network.log |

真实 CPU 测试使用临时代表性模型和明确预期，不冒充用户科研权重实测；Linux 部署为可销毁的 CI 环境，不是用户 ECS。已修复问题及失败轮次保留于 [同步断点](HUAWEI_V1.2.3_CHECKPOINT.md)，包括首次 SSH 反馈、旧启动回执、目录分离、端口、回滚兼容与发布门禁。

本地首次下载测试受到终端沙箱注入代理的 TLS 握手失败影响。改用正常网络与隔离的系统连接设置后，全部正式下载、EXE 回调及签名镜像验证通过；未关闭 TLS/主机名/哈希/签名校验，也未更改系统代理或用户日常设置。发布后下载的独立回执及日志随本地交付文件保存。

## 本地交付与现场验收

本地文件放在 `交付/华为云-V1.2.3-GitHub正式文件`，按 manager、flasher、pc、esp32、source 分目录；签名镜像位于 ota-mirror，验收记录单列。此文件夹独立于正在使用的 Hub 部署；没有替换本机常用 Hub 管理器、没有调整 Funnel、没有登录 ECS、没有刷写设备或迁移科研资产。

未执行项目共四类：实际 ECS 的既有配置/网络/升级运行；物理 ESP32 USB/OTA/断电恢复；实体 Android 操作；Windows 实际任务栏按钮恢复路径。这些均保留待验证，不计为通过。候选界面的稳定画面不能代替所有瞬态绘制路径；本次没有已知未闭环的软件阻断项，仍需以上现场验证确认真实环境行为。

用户更新时先选择 Huawei 独立组件入口；ECS 先核对主机指纹及备份，再通过新管理器部署/更新源码，验证目录、授权和推理后再更新设备。不要把 Huawei 低数字版本作为 Hub 同通道 OTA 升级；也不要用本地新镜像记录代替设备实际运行版本。
