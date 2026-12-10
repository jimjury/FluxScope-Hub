# Huawei 工作台增量同步

共享基线：main `f6fec02a903f59cfb986b7243da8e70fd32e2c09`。
Huawei 起点：`6df83ff55858aa2cd9028f422a08cbe8f3f080f2`。

## 同步范围

同步主支 PR #3 的工作台修复：清空/退出演示时重置初始化点数、样本号和进度；暂停后切换格式不再误显正在评分；新本地任务清除旧云端run参数；默认使用全部已接收范围；改善预测卡及长单位/长标题布局；删除输入区重复说明。保留浏览器示例、Web Worker、全量/抽样结果及回放。

runtime/web、runtime/site、关联浏览器测试和共享回归工作流采用主支文件。主支验收记录作为共享来源证据保留，不冒充 Huawei 本轮验收。Huawei 适配单独由完整 Huawei CI 和工作台 CI 检查。

## 保留的华为云配置

SSH/SFTP、节点专属 CA、hub-5-huawei 协议、CODE_ROOT/FLUXSCOPE_DATA_ROOT 分离、18879 回环推理端口、8766资源服务、安全限额、默认关闭远程推理、独立更新通道、版本文件、部署脚本及固件验签保持原样。原有文档与正式 V1.2.2 下载入口保留；不修改 main 或任何稳定索引。逐文件 SHA 与稳定入口快照见 reports/huawei-workspace-sync.json。

主支新增 Windows 工作台检查使用 Huawei 构建器生成带 CHANNEL=huawei 的 PC 验收程序，保留 Paramiko 依赖和真实回调检查，避免误用 Hub 更新入口。

## 测试与提交门禁

- 候选分支完整运行 Huawei CI：协议/TLS、安全与更新范围、Linux systemd 安装/更新/回退、受限 CPU GRU、共享全量回归、Windows 三工具实际打包回调、RNDIS/NCM 构建、OTA 包校验及源码归档。
- 新增两端工作台状态和几何回归沿用主支；PC 专项工作流按 Huawei 通道执行。
- 合入前确认全部适用 CI 通过，确认同步树中受保护文件 SHA 和更新索引没有变化。
- 合入后核对共享基线已成为 huawei-cloud 的祖先，复核分支 CI。

## 发布边界

本次为源码同步，不递增组件版本，不发布或替换已发布产物。Huawei 推送仍执行完整测试；仅有组件版本文件变更或明确 workflow_dispatch publish=true 时才允许进入原发布门禁，防止纯源码/文档推送尝试重复发布 V1.2.2。发布版本连续性、签名和主线隔离检查均保留。

更新实际服务器或静态网页部署后刷新工作台生效；本轮未登录用户 ECS、未更改线上证书/systemd/私有资产，也未进行实体设备验收。
