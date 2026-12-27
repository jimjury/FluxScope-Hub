# INT32 验收记录

基线、需求、契约、组件范围和独立预期见[设计](CONTRACTS_CN.md)，操作见[项目手册](../../PROJECT_WORKFLOW_CN.md)。本页记录2026-12-27固件V1.2.32、Manager V1.2.11的软件及正式发布验收。正式组件提交为 `9fa9b0713da2a7938de94dfbf4cc39e8758259d2`；后续发布工作流、测试及本文维护不替换这些不可变资产，不将V31证据算作V32通过。

| 检查 | 状态 | 证据 |
| --- | --- | --- |
| 最新主支、全局约束、历史断点与十五场景研究 | 已核对 | main 6bd0416；研究来源见设计 |
| S01/S08：服务批次、重启接管、权限、租约、未知回执 | 软件通过 | test_project_workflows、test_project_api、project_service_browser；真实HTTP/SQLite，丢失已受理回复后关窗重连仍查询原SID，暂停/取消带原租约；此组不把替身执行器称作数值推理 |
| S02/S03/S10：独立录制、触发窗口、容量与档案 | 生产C主机测试及浏览器通过 | recording_host、sd_resources_host、live_uart_host、recording_browser；实际文件写入与独立摘要，阈值/前后窗口/队列溢出、部分失败、损坏主索引恢复备份、弹出后不自动挂载、仅清理生成文件；浏览器设备HTTP明确为模拟 |
| S04：项目包与原结果迁移 | 软件通过 | project_core、test_project_api、projects_browser；真实原字节/摘要、依赖、IDB2→3保留旧库、预览不写、损坏拒绝、重复恢复、配置与标签恢复；恢复后准入待验证，导入结果不能冒充本地执行 |
| S05/S07/S11/S12/S13：健康、时钟、分析、标签与覆盖 | 软件通过 | test_project_workflows、project_core、projects_browser、test_record_identity；缺参考/缺真值保留未知，显式偏移不插值、派生不改原数据，分组/输出/审核限定候选集，Python↔JS内容身份一致 |
| S06：可配置只读仪器模板 | 真实本机TCP与浏览器通过 | test_instrument_profiles、test_instrument_capture、instrument_browser；明确构造的Modbus/MQTT协议端，只读03/04/订阅，畸形和超时拒绝，原值/校准值/单位/修订/来源保留；不是实体仪器认证 |
| S09：模型参考准入、停用与推荐 | 软件通过 | 实际浏览器CNN执行9点独立期望值，资源绑定/容差及负例、导入结果拒绝、停用权重在排队后派发前阻止启动、别名证明变为待验证后拒绝新任务 |
| S14：SDK/CLI | 软件通过 | test_project_api真实HTTP、范围和角色、固定提交ID、事件分页、完整结果/项目分块SHA、错误状态；下载超过2MiB不受元数据文档预算误限 |
| S15：联合更新与诊断 | 软件及正式EXE回调通过 | test_update_workflow、test_project_api、test_system_maintenance；源码/重启身份/镜像顺序、失败停止、可重试、维护预约排斥新运行/采集、真实执行锁不只最近历史、失败阶段脱敏；正式EXE验证真实锁及取消/失败/重试按钮，外部更新依赖明确使用替身 |
| 原模型/评分、SOC/SOH、SD/云/本地关联 | 已执行关联回归 | remote_gru_e2e真实CPU GRU与中断前缀恢复、remote_soh_e2e真实CPU CNN/分组/全曲线回放；workflow、integrated_workflow、live_worker、soh_workspace、experiment_tools、sd_resources等实际浏览器；均为隔离构造数据，无用户资产改写 |
| 真实浏览器按钮链及布局 | Chromium/Firefox/WebKit通过 | projects/project_service/recording/instrument/live_worker/workflow浏览器脚本；320/375/680/768/1024/1440与200%等效宽度检查文档及卡片横溢出、按钮至少44px；截图补充人工检查。属于浏览器移动视口，不是实体手机 |
| 桌面已有功能 | 101项通过 | desktop/tests完整执行；源与实际进程、未知归属、停止/退出/备份、状态晚回、窗口几何及旧组件关联 |
| 全量单元、原生适配器与最终开发EXE | 通过，平台项单列 | 发布候选本地全量158项中155通过、3项Linux专属发布测试随后在CI通过；原生隔离适配器23项全部通过，含真实GRU/TorchScript/ONNX多输出及存储并发；Manager最终开发EXE的PE/加载身份、实际导出、真实遗留执行锁保护和联合更新小窗口大字号/取消/失败/重试回调通过。更新依赖在该回调测试中明确使用替身，不冒称更新真实云主机 |
| 固件构建 | NCM/RNDIS通过 | IDF5.5.6附加兼容构建，生产C全部参与；本地镜像OTA禁用且不作为正式资产上传。候选及正式CI固定IDF5.5.3的双固件构建均通过 |
| 最终EXE、正式CI、发布资产 | 已独立验收 | 最终ce52候选九项工作流通过；正式main双固件及Manager独立发布工作流通过。真实产品入口下载两个完整USB镜像、全部OTA载荷和Manager EXE，核验连续版本、提交、尺寸/摘要、ECDSA签名及网页包；正式EXE的PE/运行身份、实际诊断ZIP及联合更新回调通过 |
| 未变组件 | 原资产保留 | PC V1.2.4发布498083511、Flasher V1.2.6发布499045976，发布前后资产ID及SHA256完全一致；本次不重新打包或提升其版本 |
| 真实仪器、实体手机、断电拔卡、24小时现场 | 未验证 | 仪器未确定；手机调试已由用户停止；新版实板OTA等待另一台云主机同步 |

正式发布见[固件V1.2.32](https://github.com/jimjury/FluxScope-Hub/releases/tag/hub-fw-1.2.32)、[Manager V1.2.11](https://github.com/jimjury/FluxScope-Hub/releases/tag/hub-manager-1.2.11)，对应[固件发布CI](https://github.com/jimjury/FluxScope-Hub/actions/runs/52096112855)、[Manager发布CI](https://github.com/jimjury/FluxScope-Hub/actions/runs/52096112757)及[最终功能集成](https://github.com/jimjury/FluxScope-Hub/pull/51)。两个稳定组件索引及已测试源码索引均已通过实际产品发现路径核对。

CI发现的Linux主机测试缺少mbedTLS开发头、Windows测试默认编码、云门户固定旧IndexedDB版本导致二次打开失败，均保留原验收要求修复；13788点完整云结果在三个引擎恢复通过。移动首次菜单、长名称、深色主题、延迟读取取消/恢复及异常录制片段原终态另有实际按钮回归。正式发布中遇到的更新服务HTTP503，均先通过原产品入口确认恢复再重跑失败项目；不把网络失败标作首次通过。

源码发布门禁另发现Bash直接读取Windows CRLF版本文件会保留回车。采用与固件签名相同的UTF-8 BOM/换行规范化读取，保留严格版本校验及原固件字节核验；新增真实Bash运行LF、CRLF、BOM及首尾空白用例。[流程修复](https://github.com/jimjury/FluxScope-Hub/pull/52)的两项候选工作流已通过，该维护不重新发布固件或EXE。

维护预检还检查本机实际计算锁，旧服务端口已关闭但执行器仍存活时同样阻止源码替换；使用真实OS锁验证，并重建最终开发EXE回归。已上传候选树与本地99份变更源逐文件Git blob摘要核对，避免测试文件同步遗漏。

本机私有资源、运行日志和截图不提交，CI只上传隔离构造数据的验收证据。主要问题闭环：原实验不同数据恢复误选、JSON等价值导致标签身份变化、半成品SID可见、未知回执换编号重复提交、别名准入失效、等待后停用与资源改变、损坏主索引有备份仍不可读、更新预检漏掉旧活动任务、仪器模板未进入实际采集回调，均有针对性回归。实际编译发现的C分支歧义和有界文件名格式告警已修复，未屏蔽警告。

全量本地单元运行曾因未配置Bash/OpenSSL/手册依赖与宿主Git环境失败，Windows虚拟环境启动器也使“只杀父进程”的故障模拟留下锁；补齐隔离验证环境并让故障测试终止其真实持锁进程。保留原失败日志，不把环境失败或CI待执行标为通过。

实体手机已由用户暂停调试；仪器型号、采样率及连续时长未确定，未证明任意仪器/吞吐可用；新固件实板、物理拔卡/断电、24小时现场及真实认证网络均需独立验收。本轮不声明这些已经通过。另一台云服务需更新源码、重启并同步签名镜像后，才可继续实板OTA。
