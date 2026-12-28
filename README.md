# FluxScope Hub

ESP32 固件 **V1.2.33 RC2 修订候选**在独立评审分支 `firmware/v1.2.33-rc.1` 验证；[功能与历史约束核对](docs/V1.2.33-PARITY-AUDIT_CN.md)、[RC2 范围与安装说明](docs/V1.2.33-RC2-RELEASE_CN.md)。RC1 历史资产保留；当前正式固件与稳定更新入口继续保留 V1.2.32，其他组件版本不变。

ESP32 提供设备与 SD 卡资源入口，浏览器执行兼容模型推理；电脑服务提供资源分发、受限远程推理和固件镜像。

**部署、更新、日常检查和故障处理统一从 [维护手册](docs/OPERATIONS_CN.md) 进入。**

| 组件 | 独立版本 | 发布入口 |
| --- | --- | --- |
| ESP32 固件 | 1.2.32 | [固件](https://github.com/jimjury/FluxScope-Hub/releases/tag/hub-fw-1.2.32) |
| 资源服务管理器 | 1.2.12 | [管理器](https://github.com/jimjury/FluxScope-Hub/releases/tag/hub-manager-1.2.12) |
| 电脑专业版入口 | 1.2.4 | [电脑入口](https://github.com/jimjury/FluxScope-Hub/releases/tag/hub-pc-1.2.4) |
| ESP32 烧录工具 | 1.2.7 | [烧录工具](https://github.com/jimjury/FluxScope-Hub/releases/tag/hub-flasher-1.2.7) |

以上为本分支组件版本；下载以对应组件稳定索引和已发布 release 为准。组件独立更新，服务源码使用 `source-stable`，不按仓库根 `VERSION` 或统一 latest 判断所有组件。

- [首次部署](docs/FIRST_RUN_SETUP.md) · [服务生命周期](docs/MANAGER_SERVICE_LIFECYCLE.md) · [发布规则](docs/COMPONENT_RELEASE_POLICY_CN.md)
- [SD 卡使用](docs/SD_CARD_GUIDE_CN.md) · [硬件接线与模块照片](docs/hardware/README.md)
- [资源库](docs/RESOURCE_LIBRARY_CN.md) · [SOC / SOH 工作流](docs/SOC_SOH_TASKS_CN.md) · [实验契约](docs/EXPERIMENT_PROFILE_CONTRACT.md)
- [方案、批量、离线报告与实时数据](docs/WORKFLOW_GUIDE_CN.md) · [项目、独立采集与复盘](docs/PROJECT_WORKFLOW_CN.md) · [本轮验收](docs/design/integrated32/ACCEPTANCE_CN.md)
- [扫码与连接设备管理](docs/DEVICE_ACCESS_CN.md)
- [OTA 配置](docs/OTA_SETUP_CN.md) · [下载网络诊断](docs/UPDATER_NETWORK.md)
- [本次维护设计与验收范围](docs/SYSTEM_MAINTENANCE_CN.md) · [历史文档与版本记录](docs/history/README.md)

只发布程序与公开示例；用户数据、模型权重、令牌、地址和实验记录留在用户自己的设备中。
