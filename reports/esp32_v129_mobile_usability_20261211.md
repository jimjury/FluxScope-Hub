# ESP32 V1.2.9 手机全流程交付记录

2026-12-11（北京时间）。用户指定固件V1.2.9，PR #9及发布前补核PR #10，正式产品提交 `d3a3653c6909c984fa4b8e6b0bab1f06530b7307`，源码标签 `v1.2.9`，资产标签 `hub-fw-1.2.9`。本轮通过软件/构建/签名门禁；真实手机及板卡仍待实机验收。

## 问题、修复与回归

V1.2.8登录只展开原页面操作区，没有首页跳转；V1.2.9登录和首次设密成功后直接进入设备首页，有效会话不重复设密，明确设备会话失效才回到登录。设备认证和云端推理令牌错误区分，不自动重提任务。

设备资源页、错误提示及首页的电脑专用措辞改为中性描述；手机移除localhost Python链接与桌面程序下载，浏览器推理移除不适用的Python解释器字段。浏览器指南替换Python安装/START.cmd教程，历史与内存说明改为真实保存/计算语义，删除装饰编号和资源分页实现小字。设备HTTP可达不再冒充USB已连接，页面显示设备连接。必要USB密码恢复和操作风险说明保留。更多菜单同一字号/字重/行高；输入、选择器、图表及次级弹窗按统一触控尺寸处理。

原卡片固定视口分配没有计入显示格式与统计所需高度，短屏还隐藏误差图。已用新断言在旧V1.2.8真实页面复现越界，再验证新卡每个区块完整位于框内；短屏滚动页面，限制卡片异常增高，不以隐藏统计或只测scrollWidth代替修复。人工查看了更多菜单、资源页和1024×640预测卡截图。

约束在原条款内整理，并删除UI_SYSTEM中相互覆盖的旧横轴、工具和导入约定。设计参考[web.dev触控目标](https://web.dev/articles/accessible-tap-targets)的约48px和8px间距；[WCAG2.2](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum)的AA最低24px与增强44px区分。本轮按48px设计、至少44px验收，未宣称全站WCAG认证。

## 验收环境与证据

本地Windows独立Edge配置和验证环境，GitHub Ubuntu/Chromium、实际C处理函数平台桩、ESP-IDF5.5.3 NCM/RNDIS、Windows EXE兼容回归。八组本地浏览器测试通过；最终主分支9个适用作业通过。78项桌面单元与原资源/接口/结果测试由CI执行，不与验收组数量累加。

本报告15个验收组：12通过、0失败、3未验证、0不适用；不是声称全部硬件或所有未知问题已通过。

|ID|需求/控件|状态|实际执行与证据|
|---|---|---|---|
|S01|首次设密、登录及首页跳转|PASS|5/6位边界、密码眼睛、AP首次限制、登录replace首页、已有会话免重复登录、错误密码/来源/状态失败重试；android_mobile_browser；实际C处理函数|
|S02|会话与网络恢复|PASS|明确设备认证错误才跳转重登，不重放POST；网络/云端授权错误保留本页重试，已提交服务器任务继续；android_mobile_browser；原云端任务恢复/回放回归；device-session.js|
|S03|网络管理操作|PASS|首页和网络页不再把HTTP可达冒充USB连接；扫描失败/恢复、选择SSID、空SSID、密码眼睛和清空、连接、资源地址保存/检测、亮度、诊断、断开和重启取消不提交；android_mobile_browser；合成设备API|
|S04|云资源页面|PASS|分页、搜索空结果、刷新失败保留旧结果、重试；静态和动态文案中性；资源操作协议不变；android_mobile_browser；资源接口与完整结果CI|
|S05|观测台四页面与三视图|PASS|观测台/资源与扩展/运行档案/使用指南及轨迹/指标/输入，多个宽度横竖屏，记录可见控件清单；mobile_usability_browser；实际DOM/合成数据|
|S06|菜单与次级弹窗|PASS|更多菜单字号/字重/行高统一；参数、列映射、结果日志、图表工具、其他目标、信号放大打开关闭；移除手机无效桌面入口，浏览器指南不再含桌面安装命令和装饰编号；mobile_usability_browser；Android完整工作区；截图人工复核|
|S07|触控与几何|PASS|48px触控设计（断言至少44px），选择框输入16px，标签和操作间距；320/375/680/768/1024/1440、短屏、横屏及200% CSS缩放；mobile_usability_browser；health；generic；原smoke|
|S08|当前预测卡片|PASS|旧V1.2.8真实页面复现越界；新卡完整保留显示格式、数值、逐点误差、真实值/当前误差/本点推理，逐块边界和高度断言，短屏滚动；v128-readout-reproduced.log；mobile_usability_browser；桌面卡片截图|
|S09|科研及完整工作流回归|PASS|数据/模型导入、Parquet、多目标/单位、动态10/30输入、全量指标、完整/抽样结果、回放暂停继续/速度/结束、任务切换恢复及导出；原browser_smoke；Android13788点双路径；workspace_state；resource CI；无私有科研执行|
|S10|认证与兼容安全|PASS|Host/Origin、IPv4映射IPv6、6位密码独立NVS、旧初始化兼容、会话到期/限速、authenticated状态，无OTA签名/回滚放宽；mobile_access_host实际C；原历史移动认证测试|
|S11|约束与文案|PASS|原AGENTS条款内补流程/移动尺度/双向边界；UI_SYSTEM合并过期横轴/工具/导入说明；指定电脑措辞反例继续拦截，保留USB恢复/风险说明；ui_copy_contract；文档差异复核；没有新建重复全局政策|
|S12|正式发布及既有更新器|PASS|两种USB/OTA构建、签名、8项实际资产摘要和包内网页、现有Flasher1.2.3真实检测下载；未变桌面入口/本地摘要；formal-ci.json；formal-release-validation.json；published-flasher-probe.json；component-indices-after.json|
|H01|真实手机与Wi-Fi|未验证|一加/Android Chrome、iPhone Safari真实热点、触屏、键盘弹出、mDNS/IP及锁屏恢复；未操作用户手机；浏览器模拟不替代|
|H02|ESP32硬件与更新|未验证|真实USB枚举、写入、射频、OTA、断电和回滚/NVS持久化；本轮未烧录或重启板卡|
|H03|用户真实规模与长期使用|未验证|用户数据规模、长任务、系统回收网页和热点长时间中断后恢复；软件测试为明确合成数据，不能推断真实长期性能|

首轮候选资源回归在CHANGELOG首行失配处停止：独立固件不应替换整套1.2.2头。已恢复总版本头、保留V1.2.9独立小节。跨系统回归发现文件选择组换行及跨响应式布局帧采样问题：选择组保持一行并限制状态宽度，几何在字体/布局稳定后同帧采样，原1.5px居中阈值不变。指南清理曾触发模型窗口/状态说明的原断言，恢复必要科研说明后复测，没有删掉有效断言。触控检查发现旧小尺寸控件覆盖，截图又发现过高卡片，均修正并重测后才发布。首次待发布提交在语义补核后由检查点取代，旧发布作业在创建标签前被main HEAD门禁拒绝，没有生成V1.2.9资产；新候选补齐真实连接状态和指南核查，并在最终主分支增加移动入口UI门禁。没有覆盖版本或发布中间失败候选，也未降低有效断言。

- [Workbench UI validation](https://github.com/jimjury/FluxScope-Hub/actions/runs/48808185726)
- [ESP32 signed component](https://github.com/jimjury/FluxScope-Hub/actions/runs/48808185759)

本地私有证据：`private/v129-mobile-fix/evidence`；可见控件清单、截图位于隔离源的`reports/v129-usability`。证据不含用户真实令牌、科研数据或云地址。

## 更新与交付

- [正式V1.2.9下载](https://github.com/jimjury/FluxScope-Hub/releases/tag/hub-fw-1.2.9)。8项资产实际下载核对SHA256及现有生产公钥签名，应用版本/提交、USB合并偏移与包内57个网页逐项核对。
- 本地：`交付/ESP32-V1.2.9-手机完整流程修复`，含RNDIS/NCM完整USB镜像、USB清单、SHA256SUMS和连接说明。完整USB镜像烧录0x0，不当作OTA应用；USB镜像可能覆盖NVS，必要时重新配网。
- **必须更新ESP32固件**，单刷新网页不够。现有Flasher V1.2.3的真实检测和下载按钮已取得V1.2.9，未写串口。签名/摘要/回滚条件不降低，NVS沿用V1.2.8短密码兼容方案。
- Manager V1.2.5、PC/Flasher V1.2.3及整套VERSION1.2.2保留，未重新发布三个EXE。运行中的B端未停止或部署；PC直连B端如需共享页面更新，使用既有Manager源码更新流程。
- ESP32自身热点密码仍为`FluxScope-Setup`；设备登录密码6位起，保持NVS时原密码继续有效。

参见[手机连接说明](../docs/ANDROID_V1.2.9_QUICK_START_CN.md)。待验证项为真实一加/iPhone、USB/OTA/断电回滚及长期用户数据，编译、浏览器和C平台桩不替代实机。
