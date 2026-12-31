# V1.2.27 跨端布局与内容密度

日期：2026-12-26。基线main 07457d7a4f97ce9ac7720fde715c496976d73f7c，固件上一有效版V1.2.26。用户已授权定时完成本轮R1/R2及云资源留白修复、测试后合并main/发布和本地镜像同步；不自动刷实体板。

## 需求及影响矩阵

| 需求 | 实施/消费方 | 保留契约与验收入口 |
|---|---|---|
| R01 点击无大圆、关闭右上紧凑 | 共享workspace-ui/图标、站点/专业版CSS、生成门户/健康页 | 图形16、原命中范围、键盘反馈；ui_conventions_browser、catalog_library_browser |
| R02 对比及环境按任务布局 | 实验工具、advanced真实内容容器 | 读取→目标/基准→导出，空态无空画布；experiment_tools_browser |
| R03 目标加减及文件选择 | 共享目标表单、资源导入 | 普通减号/集合添加，原顺序/值/事件，多文件选择与移除；ui_conventions_browser |
| R04 手机档案两视图及参数 | app、workspace-ui、style两副本 | 任务/入口偏好隔离、详情原名及逐目标精度、手机恢复桌面；ui_conventions_browser、android_history_browser |
| R05 SD重新识别与刷新不同 | sd-resources及共享图标 | 重新识别显式恢复，观察动作不挂载；sd_pairing_browser、sd_catalog_browser |
| R06 云资源双视图及留白 | resources.js/portal.css | 同一索引/身份/权限、实际高度测量及有界渲染、首尾导航/筛选/详情/下载校验；catalog_library_browser |
| R07 关联科研/发布 | SOC/SOH、通用轨迹、共享静态路由、签名包 | 不改计算、数据/权重/配置、不发未变EXE；共享同步、既有全量CI及正式产物验收 |

无需修改：资源协议、计算内核、Flash分区、生产签名门、Manager/PC/Flasher版本与EXE。必要共享页面源码随本次更新，EXE仍使用原独立入口。实体ESP32/SD/Android及断电回滚不在本机可验证范围，不标通过。

## 研究和决策

复核日期2026-12-26。沿用本轮已核查的[Carbon工具栏](https://www.carbondesignsystem.com/building-blocks/core/components/data-table/guidelines)、[内容切换](https://www.carbondesignsystem.com/building-blocks/core/components/content-switcher/guidelines)、[MoJ重复项](https://design-patterns.service.justice.gov.uk/components/add-another/)、[GOV.UK文件选择](https://design-system.service.gov.uk/components/file-upload/)及[WAI按钮](https://www.w3.org/WAI/ARIA/apg/patterns/button/)原则：按对象分组、明确状态、保留原生操作，不引入框架或照搬整页尺寸。

新核查[Carbon Tile](https://www.carbondesignsystem.com/building-blocks/core/components/tile/guidelines)：容器按实际内容/使用场景调整；采纳紧凑摘要与旁侧文件入口，不用固定208高度把操作推到底部。新核查[TanStack Virtual API](https://tanstack.com/virtual/latest/docs/api/virtualizer)：参考动态测量、稳定标识、滚动偏移校准；继续使用现有原生JS虚拟化，不为卡片引入新依赖。实测可见窗口，按各行最大高度累计坐标，宽度/布局/版本变化清缓存；锚点/底部位置随测量恢复。

指针与键盘区分处理，保留键盘小矩形焦点。手机按任务重排参数/环境/表单，不仅把桌面压窄；集合工具栏和项目操作分工明确。长原名摘要可截断，手机可操作详情保留全部原值。

## 失败闭环与回归

- 新增云卡测量后原目录回归暴露R2列表单行标题截断代表性源→目标名称：恢复双行摘要，不改原名和详情；原回归Chromium/WebKit通过后继续扩展几何验收。
- 扩展档案两视图验收发现紧凑列表底边距10未达项目已确认12：统一为12；隐藏摘要不再作为可见几何测量对象，保留所有实际可见控件边界断言。
- 展示动作已经明确为“展示观测台”，旧测试仍查“展示模式”：按当前真实名称查找同一按钮，保持实际进入/退出行为断言。
- 手机参数分组新增实际入口回归后，发现模型标题被归入设置、浏览器版高级设置依赖前一分组：按功能明确归属。SOH适配器替换面板后旧断点回调有重新插入已移除控件的风险，回调以原位置标记的所有权失效为终止条件，补SOH手机→桌面往返的唯一ID/选择保持断言。
- SD旧手机测试假定所有参数同时可见：SOC经真实“数据”组进入，SOH保留其原适配器入口，不跳过配对/异常/显式恢复断言。原始数值模式本应隐藏模型/映射，新增测试分别验证模式契约和响应式节点/值保持，不能误把业务隐藏判为响应式故障。
- 全量CI的catalog_snapshot_browser发现动态测量回补较早行后，DOM最后一项变成324而实际焦点在330。保留原失败断言，修复DOM顺序与视觉资源顺序一致，并绕过当前焦点节点重排相邻节点，新增End、Shift+Tab、Home及递增序号验证；不能只修视觉坐标而忽略辅助技术/键盘顺序。

测试为明确标识的构造HTTP目录/档案及真实浏览器操作，不冒充硬件或科研实测。最终执行结果、CI及正式产物源提交补充在检查点；候选源码通过不代表正式产物或实板已通过。

本地候选证据包括：Chromium/WebKit目录897项、330项筛选、六宽度/两视图、实际内容底部间距/重叠/有界DOM与首尾键盘导航；实际HTTP授权、409/429/503、取消和显式恢复及下载字节校验。72项代表性长名目录双浏览器12组与本轮布局双浏览器/两主题24组通过。档案保留全部原值详情及原曲线/报告/确认删除，新增真实参数组及回桌面测试；15组SD配对、14条构造CNN实验工具、手机可用性和校园导航关联验证通过。日志和截图保留于本地受限证据目录；公开CI将按最终提交再次验证，不上传运行私有数据。

## 规则收敛

并入原有AGENTS第3节、指南和流程，沿用EXP-003/004/005/006：内容驱动高度与虚拟坐标同步、实际留白测量、真实两视图、上下文工具栏、短表单统一滚动、输入方式反馈及重组分支回归。不新增重复总规则；示例像素与跨项目通用原则分开。


## 正式交付结果

构建提交 `cce85a18a359cb0291c7cb4c324a6187ee5922cc`，PR #38合并，V1.2.27正式发布。最终main 3工作流/19作业通过；8资产下载、签名/SHA256、双应用与87文件网页源码一致性、实际解包UI、本地/公网OTA镜像5文件字节验证通过。本地源码及镜像已备份更新，3 EXE与配置保持，服务健康。首次签名验证进程缺少cryptography，改用独立验证环境安装cryptography后完成验证，未改训练环境或降低校验。版本、入口、交付路径及实机边界见[检查点](../V1.2.27-CHECKPOINT.md)。本节为纯文档补充，不重发固件。
