# 华为云 V1.2.3 同步断点

## 范围与授权

用户明确要求保留华为云独立通道、SSH/SFTP 和云端专用功能，将各组件从上一正式 V1.2.2 连续升级至 V1.2.3，并同步主支当前能力。本次仅维护 Huawei 分支及其独立发布入口；主支、Hub 正式资产、已部署虚拟机和线上 ECS 均不在修改范围内。当前用户授权优先于 AGENTS.md 中先前“本轮不维护华为云分支”的历史范围。

同步基线：main `720685cdc2ce3b3e126c10d2c8349cf4c39890a7`；华为云旧头 `4d722b3f3188804fd94acd9acdddcd7857e971d8`。主支对应 ESP32 V1.2.43、Manager V1.2.17；这是功能来源，华为云组件继续采用自身 V1.2.3，不把主支组件编号写入华为云更新索引。

## 关联影响与验证

| 契约/入口 | 处理 | 验证入口 |
|---|---|---|
| 资源目录、SOC/SOH、模型/权重契约 | 保留主支实现，补齐部署白名单，原数据不迁移不改写 | Hub 回归、Huawei TLS、真实 CPU 小样本 |
| 不可变服务源码/可写运行状态 | CODE_ROOT 提供代码与网页，DATA_ROOT 提供配置、任务、缓存 | 独立数据根推理、systemd 部署/更新/回滚 |
| SSH/SFTP、主机指纹、私有 CA | 保留，CA 绑定节点及确切 OTA 镜像源 | Huawei 单元/协议、错误 CA、跨通道拒绝 |
| 客户端配对/授权/黑名单 | 复用主支 Panel/Registry，SSH 白名单 RPC，服务账号写数据库 | test_huawei_v123、访问注册表/网关、打包管理器 |
| 任务状态及停止 | 通过 SSH 验证真实推理服务身份、归属和允许路由 | 管理入口与 CPU/访问回归 |
| OTA、USB、网页副本 | 两种 USB 配置同步，Huawei 独立签名通道，禁止混用 Hub | Firmware 构建、OTA 门禁、共享 UI 校验 |
| 桌面更新、PE 版本、源码通道 | V1.2.3，按组件发现和校验，保留旧兼容索引 | 独立发布回归及最终 EXE 冒烟 |
| 线上 ECS / 物理 ESP32 / Android | 未连接、未刷写 | 待用户现场验收，不标为通过 |

设计依据复用 docs/HUAWEI_DESIGN_SYNC.md、docs/HUAWEI_DEPLOY.md 记录的主机指纹、独立 systemd 和节点 CA 模式；共享桌面采用主支已验收的 native_design/native_paint/access_view，不引入另一套授权界面。2026-12-30 本次检查适用条件：Windows 管理端、Ubuntu systemd 服务、ESP32-S3。新增管理协议仅走已认证 SSH，不开放公网管理端口，不扩大现有部署账号权限。

## 当前状态

本次按候选分支验证 → huawei-cloud 全量门禁 → Huawei 独立资产发布 → 公开入口回读验收交付。正式发布以 Actions 和不可变 Release 为准；最终提交、产物和验证记录另列交付报告。根 VERSION 仍为历史协议基线 1.2.2，独立组件版本均为 1.2.3。不得把源码合并、编译或模拟测试当作 ECS/ESP32/Android 实机通过。


## 集成中发现并闭环的场景

- 首轮 [52918592113](https://github.com/jimjury/FluxScope-Hub/actions/runs/52918592113)：Linux 健康检查缺少兼容字段；固件云配置测试仅提取了旧单行入口。补齐兼容返回，并恢复主支同地址留空保留令牌的实际行为，扩展 CA 保留、清除和地址切换断言。
- 第二轮 [52919451284](https://github.com/jimjury/FluxScope-Hub/actions/runs/52919451284)：新加严格准入/重启测试触发 systemd 启动限流。显式控制动作仅在真实 Result=start-limit-hit 时重置本项目预算并有界重试一次，普通失败保留，自动崩溃循环限制不变。
- 第三轮 [52919985802](https://github.com/jimjury/FluxScope-Hub/actions/runs/52919985802)：首次安装的未加载单元不能先 reset-failed，已改为先执行并核验真实失败原因；增加新装、限流和普通失败分支回归。
- 华为云管理器此前未调用新版更新器的启动确认；通过打包旧候选真实复现“GUI exited without startup acknowledgement”。复用原生首帧 reveal 入口，启动后确认回执；新打包门禁实际读取回执并操作 Windows 成功弹窗，覆盖 Manager 与 Flasher。
- 最小 Ubuntu 部署器保留 OpenSSL 验签兼容路径；仅在缺少 Python cryptography 时使用原有系统 OpenSSL，错误签名与缺少验证器均拒绝，不绕过验签。
- 本地测试一度误用真实 LOCALAPPDATA，沙箱拒绝写入；后续构建和界面测试全部改为隔离配置目录，未修改用户已部署软件配置。此限制不冒充产品缺陷。
- 原生新增滚动区域、关窗后取消旧回调；Android 形态的连接文件导入、CA 清除与保存按 320/375/680/768/1024/1440 宽度验证。浏览器私有 CA 配对需使用者先核对、信任导出证书，界面明确提示，不自动安装根证书。


## 发布前窗口检查补充

Windows 实际窗口发现：首次未配置 SSH 时，访问管理错误提示升级源码，且打开配对/准入设置的状态未统一禁用。暂缓 0a7d0b9c 的正式发布，修复配置前置条件及反馈后重新验证；此前的独立发布索引保持不变。
