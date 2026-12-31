# FluxScope 华为云独立通道 V1.2.3（候选）

本分支同步主支截至 `720685cdc2ce` 的固件、资源服务和桌面能力，保留 SSH/SFTP、节点私有 CA、受限 CPU 推理与独立 systemd 部署。Huawei Manager、Flasher、PC、固件及服务源码各自从 V1.2.2 升至 V1.2.3；主支的版本号仅标记功能来源，不混用下载通道。

安装与更新见 [华为云部署说明](docs/HUAWEI_DEPLOY.md)；本次范围与验收断点见 [V1.2.3 同步记录](docs/HUAWEI_V1.2.3_CHECKPOINT.md)。当前正在验收，尚未正式发布；以下主支历史说明作为功能参考，正式下载使用 Huawei 独立索引。

---

# FluxScope Hub

正式固件 **V1.2.43** 已发布，修复 OTA 网页提前结束等待和 SDK 接收控制：保留仍在执行的目标，短暂读超时在同一响应内继续，取消和总时限实际停止接收。[更新说明](docs/V1.2.43-RELEASE_CN.md) · [发布检查点](docs/V1.2.43-CHECKPOINT.md)。用户同步云端正式镜像后，再另行实板验收；主机及浏览器测试不代替新接收代码的设备验证。

当前实板已完成 **V1.2.40→V1.2.42** 手动 OTA，并经正常首页确认 VALID、九项配置保留；网页提前提示未确认时后台仍在执行，见[观察与接收记录](docs/design-records/2026-12-30-ota-observer-receive.md)。这次成功不关闭更早的 V1.2.41 断流，也不表示 V1.2.43 已上板。V1.2.40 的历史[实板记录](docs/V1.2.40-LIVE_ACCEPTANCE_CN.md)继续保留。

**V1.2.39** 已修复可复现的 OTA 已删除块回收失败路径，检查底层擦除结果，并增加写入/关闭诊断与逐文件关闭后读回校验。[更新与验收边界](docs/V1.2.39-RELEASE_CN.md)。电脑入口 **V1.2.6**、管理器 **V1.2.17**、烧录工具 **V1.2.11** 沿用现有正式版本，不重新打包。旧资产保留。管理器 V1.2.17 的独立授权与配套服务源码沿用已发布版本，见[操作说明](docs/MANAGER_ACCESS_CN.md)。

ESP32 提供设备与 SD 卡资源入口，浏览器执行兼容模型推理；电脑服务提供资源分发、受限远程推理和固件镜像。

**部署、更新、日常检查和故障处理统一从 [维护手册](docs/OPERATIONS_CN.md) 进入。**

| 组件 | 独立版本 | 发布入口 |
| --- | --- | --- |
| ESP32 固件 | 1.2.43 | [固件](https://github.com/jimjury/FluxScope-Hub/releases/tag/hub-fw-1.2.43) |
| 资源服务管理器 | 1.2.17 | [管理器](https://github.com/jimjury/FluxScope-Hub/releases/tag/hub-manager-1.2.17) |
| 电脑专业版入口 | 1.2.6 | [电脑入口](https://github.com/jimjury/FluxScope-Hub/releases/tag/hub-pc-1.2.6) |
| ESP32 烧录工具 | 1.2.11 | [烧录工具](https://github.com/jimjury/FluxScope-Hub/releases/tag/hub-flasher-1.2.11) |

以上为本分支组件版本；下载以对应组件稳定索引和已发布 release 为准。组件独立更新，服务源码使用 `source-stable`，不按仓库根 `VERSION` 或统一 latest 判断所有组件。

- [首次部署](docs/FIRST_RUN_SETUP.md) · [服务生命周期](docs/MANAGER_SERVICE_LIFECYCLE.md) · [发布规则](docs/COMPONENT_RELEASE_POLICY_CN.md)
- [SD 卡使用](docs/SD_CARD_GUIDE_CN.md) · [硬件接线与模块照片](docs/hardware/README.md)
- [电池电压 / 电流 / 温度 UART 接线、采集程序与网页模板](examples/battery_uart/README.md)（低压验证方案，实体硬件待验收）
- [资源库](docs/RESOURCE_LIBRARY_CN.md) · [SOC / SOH 工作流](docs/SOC_SOH_TASKS_CN.md) · [实验契约](docs/EXPERIMENT_PROFILE_CONTRACT.md)
- [方案、批量、离线报告与实时数据](docs/WORKFLOW_GUIDE_CN.md) · [项目、独立采集与复盘](docs/PROJECT_WORKFLOW_CN.md) · [本轮验收](docs/design/integrated32/ACCEPTANCE_CN.md)
- [扫码与连接设备管理](docs/DEVICE_ACCESS_CN.md)
- [OTA 配置](docs/OTA_SETUP_CN.md) · [下载网络诊断](docs/UPDATER_NETWORK.md)
- [本次维护设计与验收范围](docs/SYSTEM_MAINTENANCE_CN.md) · [历史文档与版本记录](docs/history/README.md)

只发布程序与公开示例；用户数据、模型权重、令牌、地址和实验记录留在用户自己的设备中。
