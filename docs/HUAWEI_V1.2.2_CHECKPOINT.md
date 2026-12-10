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

GitHub 候选 CI 待运行。软件、最终产物、签名验证与用户真实 ECS/Windows/ESP32 实机验收分开记录。
本次没有登录用户 ECS，没有更改线上 systemd/证书/实验资产，没有执行实体 USB 或断电测试。CI 成功不能替代这些实机验收。
