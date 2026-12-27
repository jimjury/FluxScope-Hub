# 下一轮更新：历史盘点与研究取舍

状态：规划依据，非功能验收。日期2026-12-26；代码基线 cf529092186a096d878a2beee6dc165632b6ba0b。范围与文件职责见[总方案](../NEXT_UPDATE_PLAN_CN.md)。

## 1. 核对的既有说明与约束

- 根 AGENTS、README、CHANGELOG，当前 V1.2.30 检查点，维护手册与独立组件发布规则。
- [整体执行链/恢复方法](../INTEGRATED_SYSTEM_DESIGN_CN.md)、[统一设计入口](../DESIGN_GUIDE_CN.md)、[原用户手册](../USER_GUIDE_CN.md)。历史用户手册明确版本，不能用旧描述覆盖新实现。
- [实验契约](../EXPERIMENT_PROFILE_CONTRACT.md)、runtime/docs 中模型/适配器/数据/评分/UI约束、既有实验工具与资源来源契约。
- [扫码访问研究](2026-12-26-qr-mobile-access.md)、[五分钟刷新修复](2026-12-26-qr-refresh-stability.md)、[OTA诊断设计](2026-12-26-ota-download-diagnostics.md)、[镜像就绪设计](2026-12-26-ota-readiness.md)。

本次没有改变这些总约束，没有修改权重、数据、评分、引脚或实体设备；只建立下一轮设计。

## 2. 历史版本证据

| 基线 | 检查对象/事实 | 对新设计的约束 |
| --- | --- | --- |
| V1.2.26 d17a08e564469a7657309f1d7f4b382364bae438 | 与当前 `fetch_release` 函数对照；同版镜像继续查正式源的分支原本已存在 | 这是既有策略不足，不能说成新管理器强行改变来源；新逻辑须显式改变并回归 |
| V1.2.27 cce85a18a359cb0291c7cb4c324a6187ee5922cc | 旧诊断不能保留每个来源/TLS错误；USB 完整安装后曾出现空云地址、零节点快照 | 恢复配置与来源选择分别检查；不能把缺配置归因为镜像服务器失败 |
| 管理器更新前 2e0a9f2ae1736dddd9324af17be7bcc7a1be7abf | 原镜像 URL、同版选择策略和签名边界与后续版本对比 | 保留已工作的镜像入口；后续验证/诊断扩展不能改变有效载荷和鉴权语义 |
| V1.2.28 6f96056bf4526e010a08e3537645133be63a7ab7 | 同一 OTA 传输基础，新增扫码和多会话等能力；不能以新页面掩盖旧传输问题 | 历史客户端、QR、设备会话与升级互相回归 |
| V1.2.29 bd5f73afdeee11d27b540d8dfc32d27bb3938641 | 最近16个请求、分来源/阶段/TLS/后验证诊断；同版镜像后 GitHub 超时可回落到镜像结果 | 新重试共享预算，继续保留完整失败链；不要为界面轮询复制大快照 |
| V1.2.30 cf529092186a096d878a2beee6dc165632b6ba0b | 扫码页五分钟静默刷新、等高卡片与移动设备文案；实体 OTA 重试后应用 valid | 新工作流不破坏已确认的文案、空间、刷新与成功判定 |

V1.2.26 与管理器更新前基线的 `fetch_release` 选择函数均已逐字与当前比较，一致。历史源码只读用于对照，不回退整个项目或覆盖近版本修复。

## 3. 实板故障能证明什么

2026-12-26 实际 V1.2.29→V1.2.30 升级：签名镜像可发现；网页包1,220,474字节完整下载/验证并写入。首轮镜像应用只收到20,003/1,336,048字节，报 `ESP_ERR_HTTP_INCOMPLETE_DATA`；备用 GitHub 请求随后连接/TLS失败。失败后仍是旧应用，没有切换到不完整应用。正常重启后第二轮从镜像完成下载、重启并确认新应用 valid、版本/提交正确，原云端节点配置保留。

证据保留在本地实板验收资料，不把私有地址、原始诊断、会话信息或用户实验资料放入公开文档。事实不等于根因：尚未独立证明是 AP、Funnel、会话空闲、内存碎片或其他单一因素。P1 必须把20,003字节截断纳入可控复现，而不是用重启成功证明已修复。

## 4. 已有能力源码盘点

| 功能 | 直接依据 | 已有范围与真实增量 |
| --- | --- | --- |
| OTA/镜像 | firmware/main/ota.c `perform_https/fetch_release/update_task` | 已有零字节旧连接新建、来源回退、签名/摘要/备用分区；缺同来源部分文件有界重试与同版结束策略 |
| 有界诊断 | firmware/main/ota_diagnostics.h、ota.c、health.html | 已有16条与忙碌时轻量查询；不能为重试增加无限日志或扩大TLS时快照 |
| Wi-Fi | firmware/main/main.c `network_tick`、事件与断开处理 | 已有约5秒重连和 wifi_wanted；需原因分级与网络代次，不是“从零添加自动重连” |
| SD结果 | firmware/main/sd_resources.c `save_result/dispatch` | 已有空间检查、排他.part、SHA、flush/fsync、关闭读回、rename、忙碌锁；补幂等回执和掉电识别，不把现有同步功能当未实现 |
| 兼容检查 | runtime/app/contract.py、dataio.py、hub.py；runtime/browser/experiment-contract.js、resource-catalog.js | 已有多种局部验证；统一结果、来源/执行器能力和开始前再次验证 |
| 方案/批量 | runtime/site/experiment-tools.js `capture/restoreControls/planRequest/startQueue` | 已有30方案、50队列项、真实 /api/start 与运行恢复；缺跨端修订绑定、提交幂等和服务端批量调度 |
| 对比 | 同文件 `compatible/comparisonRows/renderCompare` | 已有最多四条曲线、共同样本与导出；当前输入映射等限制需与公平评估域分离，不能直接混算不同输入实验 |
| 结果/恢复 | runtime/app/worker.py、storage.py、server.py；runtime/browser/bridge.js | 已有事件/CSV/请求/统计、恢复机制、IndexedDB资源与运行；缺统一完整性清单和所有来源一致的追溯 |
| 离线/回放 | runtime/site/app.js、web/portal/mobile-history.js、浏览器bridge | 已有本地云结果与回放；补可移植冷启动查看、导入和容量/完整性语义 |
| 实时接入 | 当前上述运行端未发现通用串口/ESP32实时来源契约 | 是本轮真正新增的输入能力；需新连接/帧/在线模型验证，不能靠现有CSV推理冒充 |

这里的源码盘点不是对既有全部功能重新验收，也不推断未执行的硬件场景通过。当前 SDK 为5.5.3，idf_component 范围 >=5.5,<6.0；不能照最新版6.x文档直接升级依赖。

## 5. 官方资料与采纳决定

查阅日期均为2026-12-26。以下仅摘取与决策有关的原则，具体状态机和字段为本项目设计。

| 编号 | 原始来源 | 相关结论与本项目决定 |
| --- | --- | --- |
| S01 | [Espressif 5.5.3 ESP32-S3 HTTPS OTA](https://docs.espressif.com/projects/esp-idf/en/v5.5.3/esp32s3/api-reference/system/esp_https_ota.html) | SDK具有分段与恢复配置；本项目还需联合网页/应用一致性。先从头安全重试，Range作为端到端验证后的后续优化，不直接替换实现 |
| S02 | [Espressif 5.5.3 Wi-Fi](https://docs.espressif.com/projects/esp-idf/en/v5.5.3/esp32s3/api-guides/wifi.html) | 断线影响套接字，应用要管理重连；采用单控制器、原因分类、失效旧连接，保留用户主动断开 |
| S03 | [AWS：超时、重试、退避和抖动](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/) | 采用有界重试和退避；写操作先有幂等身份，提交未知先查询，不层层叠乘重试 |
| S04 | [FatFs sync](https://elm-chan.org/fsw/ff/doc/sync.html)、[rename](https://elm-chan.org/fsw/ff/doc/rename.html)、[应用说明](https://elm-chan.org/fsw/ff/doc/appnote.html) | 同步降低丢失风险，关闭后改名；应用层提交/回执可识别半成品，但不宣称FAT掉电原子事务 |
| S05 | [MDN Web Serial](https://developer.mozilla.org/en-US/docs/Web/API/Web_Serial_API)、[串口可读流](https://developer.mozilla.org/en-US/docs/Web/API/SerialPort/readable) | 能力和安全上下文受限，需用户授权；电脑采集桥为兼容路径，受支持浏览器另可直连，手机不承诺USB直连串口 |
| S06 | [MDN Web Share](https://developer.mozilla.org/en-US/docs/Web/API/Web_Share_API)、[canShare](https://developer.mozilla.org/en-US/docs/Web/API/Navigator/canShare) | 分享依赖上下文与实现；采用用户触发和能力检测，统一下载后备，不要求设备HTTP页总有系统分享 |
| S07 | [MDN存储配额/清退](https://developer.mozilla.org/en-US/docs/Web/API/Storage_API/Storage_quotas_and_eviction_criteria)、[Storage API](https://developer.mozilla.org/en-US/docs/Web/API/Storage_API) | 浏览器存储不是永久档案；分块与配额处理，持久化请求只作尽力能力，关键结果可导出迁移 |
| S08 | [MDN Service Workers](https://developer.mozilla.org/en-US/docs/Web/API/Service_Worker_API/Using_Service_Workers)、[安全上下文](https://developer.mozilla.org/en-US/docs/Web/Security/Defenses/Secure_Contexts) | 普通HTTP设备IP不等于localhost；HTTPS/localhost可按能力缓存，设备断开冷启动用便携查看器，不要求关闭浏览器安全机制 |
| S09 | [MLflow实验跟踪](https://mlflow.org/docs/latest/tracking)、[数据跟踪](https://mlflow.org/docs/latest/ml/dataset) | 借鉴运行身份、输入/参数/产物分离与版本引用；不引入完整MLflow服务或依赖，也不上传原科研资产 |
| S10 | [W3C PROV概览](https://www.w3.org/TR/prov-overview/) | 借鉴实体—处理活动—派生结果关系；用轻量运行清单表达，不要求RDF/图数据库 |
| S11 | [MDN WebSocket](https://developer.mozilla.org/en-US/docs/Web/API/WebSocket) | 普通WebSocket不自动解决背压；首版设备采用有界HTTP游标分批读取，仍显式检测覆盖和缺口 |

## 6. 不采纳或暂缓

- 不加一套新的实验工作台、在线二维码/外部模型服务、MLflow部署或消息中间件。
- 不把 Range 等同于自动可靠续传，不在没有同对象/偏移验证时拼接固件字节。
- 不默认升级 SDK、扩大 Flash 分区、关闭证书/签名、改变 USB 类或电脑网络设置。
- 不把所有输入映射不同的运行永远禁止对比，也不放宽到只看模型名称就排名；先分清评估域与实验变量。
- 不把“结果存在浏览器”写成“关设备后任何手机都可离线打开”；不依赖普通HTTP上的高级浏览器能力。
- 不自动采集到 SD、访问全部串口、发送串口控制命令或自动上传分享。每个来源有明确连接和保存动作。

## 7. 从历史错误导出的检查项

新设计必须覆盖：空云端地址与镜像不可达分开、同版镜像不再无谓请求GitHub、镜像失败不被备用源覆盖、部分应用下载不追加旧偏移、接收成功不等于写入确认、弹出后刷新不重新挂载、显示百分比不改原值、输入名不固定、方案切换不残留旧资源、未知提交不重复启动、旧异步响应不覆盖新选择、长字段不挤出控件、普通HTTP能力有后备、发布产物与实际运行版本相同。

这些具体场景映射到[验收矩阵](../design/next-update/ACCEPTANCE_CN.md)，稳定通用要求沿用AGENTS及原设计知识，不在这里再升级一套重复总约束。
