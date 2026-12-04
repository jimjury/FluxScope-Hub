# 功能导向型极简 UI：实施示例

全局强制规则以仓库根目录 [AGENTS.md](../AGENTS.md) 第 3 节为唯一来源。本文件仅保留 UI 实施示例及术语例外，避免重复维护规则；观测台具体交互参见 [UI_SYSTEM.md](../runtime/docs/UI_SYSTEM.md)。

## 文案清理示例

| 禁止 | 替代方式 |
|---|---|
| WORKSPACE / 01、LIVE SIGNAL、CRYSTAL READOUT | 删除；保留实际功能标题 |
| READY TO OBSERVE、PAUSED 等重复状态翻译 | 单一中文运行状态 |
| INPUT STREAM、INFERENCE ENGINE、LIVE OUTPUT | 输入数据、推理模型、预测结果（仅保留必要功能标签） |
| LATENCY、WORKER RSS 的重复英文副标 | 中文指标名称与真实单位 |
| 宣传口号或品牌英文小字 | 删除 |

RMSE、MAE、CPU、GPU、USB、Wi-Fi、OTA、Flash、PSRAM、CSV、JSON、MiB 等具有技术意义，不因英文或字号较小而删除。错误原文、诊断日志与源路径仍可保留用于定位问题。


## 长标识与操作组的实施示例

设备健康中心的固件提交号不应以 40 位 SHA 直接挤占状态卡片。建议卡片显示前 8 位加省略号，并将完整 SHA 放入 title 与 aria-label，既保证布局，也保留排障信息。操作按钮应放在独立的 flex 操作组中，gap 10px；与上方输入至少留 12px，卡片底部保留至少 16px。示例页面为 firmware/main/health.html，对应浏览器几何回归为 tests/device_health_browser.py。
