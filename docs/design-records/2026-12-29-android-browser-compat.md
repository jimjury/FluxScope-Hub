# Android 浏览器兼容排查（2026-12-29，本地候选）

## 用户目标与证据边界

保持已确认的页面风格、全部 SOC/SOH、SD 资源与推理逻辑，修复手机参数、更多及关联内容弹窗尺寸。用户确认 Chrome 是整个应用退出到桌面；百度无法进入的具体错误阶段尚不明。不能将这三件事视为同一个已确认根因，也不能用桌面移动视口验收替代 Android 系统验收。

当前仍为本地候选，未修改固件版本、正式资产、主分支或板卡。V1.2.36 的既有实板业务流程通过，不代表用户本次报告的 Android 显示与浏览器进程稳定性通过。

## 历史实现与受控复现

比较 V1.2.32 对应祖先 `1ceaf033d3ef05fa139019102ee4494d3ac3e594` 与已发布 V1.2.36 `43de87e1a940a4c3c7c037effb988b596a4b6d12` 的完整静态资源。旧版依靠原生 fixed 四边约束撑开弹窗；新版额外把 visual viewport、CSS zoom 与 CSS 像素换算后写死宽高。

受控 CSSOM 兼容场景把根 zoom 返回格式从数字 `1` 改为 `100%`：旧版仍为 366×820，新版变为 48×48（390×844 视口）。这证明新版算法存在可复现的单位处理缺陷，**不是已经测得 OPPO 浏览器使用该返回格式**。未针对厂商、UA、设备型号建立特判。

旧验收中的 android 命名和手机视口并不表示运行在 Android 系统。历史记录与本次测试均明确区分原生设备和桌面引擎。

## 研究、采用方案与关联影响

查阅日期：2026-12-29。

| 来源 | 本项目采用与边界 |
| --- | --- |
| [MDN zoom](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Properties/zoom) | 接受数值和百分比，剩余需要读取 zoom 的位置统一正规化；弹窗布局直接取消跨单位换算。 |
| [Chrome Android 视口与键盘行为](https://developer.chrome.com/blog/viewport-resize-behavior) | 区分布局与可视视口；保留用户缩放，增加 interactive-widget=resizes-content，支持的引擎在键盘出现时调整布局。未声称不支持该指令的引擎也具有相同行为。 |
| [Chrome 内存排查](https://developer.chrome.com/docs/devtools/memory-problems) | 记录时间序列、节点和 JS heap，避免从“应用退出”直接推断网页内存泄漏；系统/GPU/原生进程问题仍需真实 Android 退出日志。 |

手机内容弹窗恢复原生 fixed 四边间距、auto 宽高，不再根据 CSSOM zoom 或 visualViewport 手动计算尺寸。保留原 dialog、内容节点、事件、取消/返回历史、业务状态；桌面恢复每个原始内联样式及优先级。短确认框继续使用原设计。清除与新规则冲突的旧参数/更多高度规则。

| 消费入口 | 处理 |
| --- | --- |
| 参数、更多、SD、运行详情及原关联内容弹窗 | 同一自然布局规则；原控件、节点与业务回调保留。 |
| 信号分页与布局宽度判断 | 共用百分比/数值 zoom 解析，不修改信号、模型、指标或数据。 |
| 手机↔桌面、横竖屏、系统返回 | 回归原样式归还、关闭历史和内容节点归属。 |
| runtime/site 与 runtime/web | 自动同步脚本及样式，两个入口同步修改 viewport 元信息。 |
| 云端鉴权、设备 Origin、SD 重识别、仪器协议 | 不扩大权限，不改变契约或状态逻辑；SD/SOH 关联行为回归。 |
| 管理器、烧录工具、PC EXE | 无源码或协议变更，不重新发版。 |

## 已完成检查

- `tests/mobile_dialog_compat_browser.py`：Chromium、Firefox、WebKit 全通过。实际根缩放 1/1.5/2、百分比 CSSOM 及不一致返回值场景，验证参数/更多/SD 实际边界、横向溢出、桌面样式恢复。受控兼容条件不冒充厂商实测。
- `tests/observatory_field_parity_browser.py`：三引擎通过。原 SOH 控件、SD 来源与迟到初始化、多段 19 选项、真实 CNN 双组 18 点及独立期望值、节点归还、无高级 CSS/VisualViewport 后备和缩放检查保留。以真实几何取代原先读取 style.height 数字的实现细节断言。
- `tests/android_history_browser.py`：通过原返回/关闭、失败重试、任务恢复与不重复提交链路（模拟服务器，桌面引擎）。
- `tests/ui_conventions_browser.py`：Chromium 双入口通过，覆盖档案完整名称与操作、弹窗 X/Escape/取消、六种宽度、两种主题及 200% 缩放；`tools/sync_resource_ui.py --check` 确认共享资源副本一致。
- `tests/candidate_parity_inventory.py`：V1.2.32 的 153 份原文件无缺失或空文件；这只是完整性检查，不能替代业务验收。
- 十万行公开合成数据，生产 GRU 推理、ZIP 导出、完整性与 100000 点回读通过。390×844、DPR3 的桌面 Chromium 手机视口，推理耗时约 22.30 秒；完成后再采样 60 秒，节点数稳定，未出现持续布局循环或浏览器退出。JS heap 不能代表 Android 浏览器整个进程或 GPU 内存。
- 修改通过 `git diff --check`。本次不改预测值、精度、采样或模型执行速度来掩盖稳定性问题。

原始基线、最小复现、持续运行脚本与 JSON 位于本机 `F:/ESP32_Projects/Android_Compat_20261229`；新增跨引擎回归留在仓库 tests 下以便后续自动验证。

本地候选截图：`reports/mobile-dialog-compat/chromium/parameters.png` 与 `more.png`。它们来自桌面引擎手机视口，可审阅布局，不能作为真实 OPPO 通过证据。

## 未验收项目与下一步证据

OPPO 原生浏览器显示、真实 Android Chrome 整个进程退出、百度入口失败均未标记通过。已请求在用户允许 USB 调试时采集真实退出日志；不再反复索要型号，也不据此要求用户更换浏览器。百度需辨别请求未到设备、入口重写、鉴权拒绝或脚本失败，不能放宽 Origin/TLS 作为未经证实的兼容修复。没有相应证据前，不发布“已全面解决安卓兼容”的正式版本。

本记录归并现有 EXP-004/005/006 的视口、真实用户链路与证据要求，不新增同义总约束。
