# 华为云 V1.2.2 主线同步检查点

共享基线：main 9e4d03c77c7683dd23586e8db13dfb2f0bbc7ab9。
Huawei 起点：1120b083907e2062a0241079d46caff7eabe7ad1。
本文件记录同步范围和实际验收，未执行项目不得标记通过。

## 需求与适配

| 需求 | 实现 | 验证 |
|---|---|---|
| 设备健康、长标识、备用 USB 入口、脱敏导出 | 主线健康中心与固件共享实现 | device_health_browser.py；RNDIS/NCM CI 构建 |
| 多节点与原任务节点绑定 | 每节点保存独立 CA/读取令牌；代理请求使用目标节点证书 | multi_node_browser.py；Huawei 协议与证书隔离测试 |
| CPU 任务持久化、队列与恢复 | 保留 CODE_ROOT/FLUXSCOPE_DATA_ROOT 分离；进程锁与轨迹前缀校验在数据目录执行 | remote_gru_e2e.py --huawei |
| 完整结果与抽样回放 | 复用主线版本化分块、IndexedDB 保存、原服务器指标 | 全量、抽样、版本和回放浏览器测试 |
| 独立更新 | Huawei 专属 manager/flasher/pc/source/esp32 索引与清单 | 独立发现、通道拒绝、版本连续性、发布脚本测试 |
| 签名 OTA 与镜像备用下载 | Huawei 固件仅信任 huawei-fw 标签；镜像 TLS 使用该节点 CA，正式源使用公共 CA | OTA 包验签与异常测试、两种固件构建 |
| 华为云服务维护 | SSH/SFTP、systemd、CPU/内存限额、原证书和数据目录保留 | Linux 安装、更新、回退 CI |
| 旧更新器兼容 | 完整 V1.2.2 作为一次迁移桥，旧 Huawei 通道保留，Hub main/latest 不变 | 发布后下载逐字节验证及主线索引快照 |

## 版本和更新方式

Huawei 以前一正式 V1.2.1 为基础递增到 V1.2.2；主线固件/管理器 V1.2.4 与桌面 V1.2.3 是另一通道的版本，不能据此跳号。
首次同步包含全部受影响组件，之后可通过 Huawei 工作流 components 输入选择单个组件；只有目标组件构建、发布和切换其稳定入口。

- 管理器：huawei-manager-stable/release.txt。
- 烧录器：huawei-flasher-stable/release.txt。
- PC：huawei-pc-stable/release.txt。
- 服务器及本地源码：huawei-source-stable/release.txt。
- 固件：huawei-esp32-ota-stable/firmware-release.txt。
- 旧 huawei-stable 保留完整兼容迁移清单；未来单组件更新不改写该清单。
- 初次迁移从旧 EXE 完整更新或手动下载新版；旧设备先通过 USB 安装包含 OTA 支持的完整 Huawei 镜像。不要使用主线固件替换 Huawei 固件。
- 在更新服务器源码后，通过管理器「同步固件镜像」下载并验签正式 Huawei 包，再经已验证 SSH 上传。服务器再次验签和哈希校验后原子切换镜像。同步失败保留旧镜像，私钥不进入管理器或服务器镜像。
- 生产公钥与私钥全部未配置时，仅发布完整 USB 镜像和 EXE；仅配置一项或签名/镜像身份验证失败会阻止发布。绝不提供无签名无线 OTA。

## 保留的云端边界

只读 HTTPS 8766 默认回环；受限推理默认关闭，开启需要独立令牌、独立 CPU 环境、固定回环 18879、CPUQuota=100%、MemoryMax=768M。资源服务 MemoryMax=384M。不公开 18879，不改动 AB-Center/n8n/SSH，不安装全局 CA，不迁移私有训练资产。
设备节点切换不复用另一节点的 CA；私有 CA 模式不向未信任该证书的浏览器自动提供直连链接。新地址必须重新提供对应证书/令牌。

## 实际验收

2026-12-10 已完成代码同步、正式构建发布和发布后 Windows 入口验收。

- 正式产物提交：a686ad19abce897c29d414879c1e1b72c5598c54。
- [候选 CI 48455977395](https://github.com/jimjury/FluxScope-Hub/actions/runs/48455977395)：10 个构建/验证作业通过，发布按候选门禁跳过。
- [正式 CI 48457434071](https://github.com/jimjury/FluxScope-Hub/actions/runs/48457434071)：11 个作业全部通过，包括正式发布、产物回下载逐字节验证与 Huawei 独立索引切换。
- [发布后 Windows 验收 48458442222](https://github.com/jimjury/FluxScope-Hub/actions/runs/48458442222)：五个正式入口实际发现、下载、长度/SHA256/版本校验；三个已发布 EXE 的实际回调；烧录器已发布 EXE 实时更新检测、固件下载、内置引擎和手动选择按钮；同一正式源码的 Manager 真实 Tk 更新检测与同版本无需更新按钮，均通过。该作业直接下载正式 EXE，未重新构建产物。
- Windows 桌面单测 75 项、Huawei TLS 单测 3 项、同步与通道/范围/镜像单测 11 项通过；未把这些单测数量与浏览器/集成检查相加成一个虚构总数。
- 真实 CPU GRU 的中断、残缺轨迹修复、前缀重建、指标一致性和输入变化拒绝通过；这里使用合成测试数据，不代表重新评估用户全部实验权重。
- Linux systemd 安装、导入、升级、回退、启停、私有 CA TLS、验签镜像导入/在线读取、签名失败保留缓存、资源鉴权保持，均在一次性 CI runner 实测。
- RNDIS/NCM 完整镜像与应用、配套网页构建通过；生产签名、镜像身份、嵌入公钥及 SHA256 验证通过。全量/抽样结果、回放、节点绑定及多视口健康页面等浏览器回归通过。
- 早期候选曾因新增 C 条件语句的缩进告警导致固件编译失败；已修复语句边界，最终两种构建均通过。后续候选替换取消的旧作业不作为通过证据。
- Git 对比确认 Huawei 已包含当前 main 的全部提交，behind_by=0。主线 main、原 latest Release 469106126 的七项资产 ID/大小/SHA256 和四个 Hub 稳定索引逐项核对不变。
- 公开产物、逐文件大小/SHA256 与完整更新入口记录见 [机器可读验收记录](../reports/huawei-v1.2.2-release.json)。

软件、最终产物、签名验证与用户真实 ECS/Windows/ESP32 实机验收分开记录。
本次没有登录用户 ECS，没有更改线上 systemd/证书/实验资产，没有执行实体 USB 或断电测试。CI 成功不能替代这些实机验收。


## 交付文件

| 组件 | 正式下载 | 版本 |
|---|---|---|
| 华为云管理器 | [Manager](https://github.com/jimjury/FluxScope-Hub/releases/tag/huawei-manager-1.2.2) | V1.2.2 |
| 烧录器 | [Flasher](https://github.com/jimjury/FluxScope-Hub/releases/tag/huawei-flasher-1.2.2) | V1.2.2 |
| 电脑工作台 | [PC](https://github.com/jimjury/FluxScope-Hub/releases/tag/huawei-pc-1.2.2) | V1.2.2 |
| 设备固件及签名 OTA | [RNDIS/NCM 完整镜像、应用、网页和清单](https://github.com/jimjury/FluxScope-Hub/releases/tag/huawei-fw-1.2.2) | V1.2.2 |
| 服务器及本地源码 | [Source](https://github.com/jimjury/FluxScope-Hub/releases/tag/huawei-source-1.2.2) | V1.2.2 |
| 旧更新器兼容整套包 | [完整 V1.2.2](https://github.com/jimjury/FluxScope-Hub/releases/tag/huawei-48457434071-1) | V1.2.2 |

旧 Huawei V1.2.1 资产保留。版本号按照 Huawei 自身上一有效正式版本连续递增；这不表示落后于主线功能。

## 用户更新重点

1. 更新 Huawei Manager 与 Flasher；在管理器更新服务器及独立本地源码。部署继续保留数据、权重、CA、令牌和旧程序回退位置。
2. 旧 Huawei 设备首次通过 USB 安装新的完整 Huawei 镜像；Win10/11 通常使用 RNDIS。不要选择 OTA 应用文件进行完整烧录，保持原硬件和 16 MB / 0x0 要求，先备份设备。
3. 导入/确认连接配置后，使用「同步固件镜像」将正式签名包同步至该服务器；后续独立固件发布后按需再次同步。实际设备更新仍需本人确认并保持供电。
4. PC 工具仅在使用电脑独立入口时更新。此后各组件分别检测和更新，不能为凑版本而重新发布其他组件。
5. 以上服务器部署、实体 USB 与真实设备验收尚未由本轮执行；本轮完成的是 GitHub 分支、构建、发布及 CI 软件验收。

## 2026-12-10 工作台源码增量同步（未发布）

本轮共享源码基线为 main `f6fec02a903f59cfb986b7243da8e70fd32e2c09`，华为云起点为 `6df83ff55858aa2cd9028f422a08cbe8f3f080f2`。同步 PC/浏览器工作台的清空状态、暂停显示、历史链接、默认全量范围及预测卡布局修复，并保留全部华为云专用实现。此增量不包含在上述已发布 V1.2.2 资产内，没有重新发布 EXE、源码包或固件；版本和独立稳定索引保持原值。

Huawei CI 及新增工作台验收必须通过后才合入 huawei-cloud。无版本变更的分支推送不触发发布，显式发布或版本递增仍遵守原有完整门禁。详见 docs/HUAWEI_WORKSPACE_SYNC.md 与对应 PR/Actions。未登录用户 ECS，线上 CA、数据目录、systemd 与实验资产不属于本轮修改。
