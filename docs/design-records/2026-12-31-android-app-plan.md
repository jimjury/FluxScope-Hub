# Android App 方案依据与决策记录

日期：2026-12-31。状态：规划决策，未实现/未验收。方案正文唯一维护在[Android App总体规划](../ANDROID_APP_PLAN_CN.md)，执行状态在[检查点](../ANDROID_APP_CHECKPOINT_CN.md)。

## 上下文与证据

用户希望以Android App承接已有ESP32手机网页，连接、观察、控制与资源读取更便捷；主要是手机自身开热点，既有B端继续运行。之前取消的异地设备控制和iOS不因新增App恢复范围。本次只授权规划文档放入分支。

已核对主支720685cdc2ce3b3e126c10d2c8349cf4c39890a7的README、CHANGELOG、V1.2.43发布/检查点、手机认证/mDNS源码、Manager授权说明、原Android网页设计和历史兼容调查，以及完整Git树。正式渠道为固件43/Manager17/PC6/Flasher11；原Android候选工作流是网页/固件测试，不是原生APK。

原厂商退出、视口单位、返回竞态、SD显式恢复、黑块首帧与状态只写变化值等经验继续适用，但不把Windows实现API套到Android，也不把既有浏览器测试改名成Android实机通过。

## 官方资料与本项目适配

以下资料于2026-12-31查阅或复核；实施SDK、平台策略或问题变化时再核查。采用的是适用机制与原则，不是复制外部页面或引入其全部框架。

| ID/来源 | 适用条件 | 采用与理由 | 不作出的推断/后续验证 |
|---|---|---|---|
| R1 [Android网页集成](https://developer.android.com/develop/ui/views/layout/webapps) | 已有自有网页，需要原生能力 | 原生连接/文件，WebView复用观测台 | 不推断WebView比浏览器更稳定或自动支持全部模型；实机验证S1 |
| R2 [TWA](https://developer.android.com/develop/ui/views/layout/webapps/trusted-web-activities) | 站点与App通过Digital Asset Links关联 | 本轮不作为首选；项目有动态局域网设备地址和原生网络/文件需求 | 不宣称TWA完全不可用；未来纯HTTPS站点可另评估 |
| R3 [Wi-Fi基础设施](https://developer.android.com/develop/connectivity/wifi/wifi-infrastructure) | 连接近场设备、保存/选择网络 | 区分系统网络请求、用户确认和互联网连接 | 不保证热点主机可访问所有客户端，不全局绑定网络后假设云端仍通；S2 |
| R4 [NSD](https://developer.android.com/develop/connectivity/wifi/use-nsd) | 局域网DNS-SD/mDNS可达 | 复用固件已有_http._tcp，发现后验证设备身份 | 发现不到保留扫码/地址，发现到不等于已登录或可信 |
| R5 [局域网权限](https://developer.android.com/privacy-and-security/local-network-permission) | 目标SDK/系统局域网访问策略 | 实施时按实际目标版本确认权限、拒绝反馈和WebView继承行为 | 不把当前资料里的特定版本过渡策略固化成所有未来Android规则 |
| R6 [WebView原生桥](https://developer.android.com/privacy-and-security/risks/insecure-webview-native-bridges) | 网页与原生消息/接口 | 最小桥、可信来源、上下文与消息校验，外链不带桥 | 不对任意设备HTTP内容开放本机权限；S3 |
| R7 [WebView文件包含风险](https://developer.android.com/privacy-and-security/risks/webview-unsafe-file-inclusion) | file/content访问与JS组合 | 不使用宽泛file权限解决导入；使用系统授权URI和受控适配 | 不把禁用CORS、忽略SSL作为兼容修复 |
| R8 [WebView状态](https://developer.android.com/develop/ui/views/layout/webapps/manage-state)与[对象管理](https://developer.android.com/develop/ui/views/layout/webapps/managing-webview) | Activity/renderer可能被系统回收 | 有界保存导航，业务检查点独立，renderer异常明确恢复 | saveState不等于保存推理worker、权重或服务器执行状态 |
| R9 [ProfileStore](https://developer.android.com/reference/androidx/webkit/ProfileStore)及[Profile](https://developer.android.com/reference/androidx/webkit/Profile) | 支持MULTI_PROFILE能力的WebView | 先探测能力，评估按可信身份隔离Cookie与WebStorage | Android系统版本不足以证明支持；后备必须验证IndexedDB与同IP串号；S4 |
| R10 [系统文件访问](https://developer.android.com/training/data-storage/shared/documents-files) | 用户选择/创建/分享文件 | SAF与明确授权URI，保留真实文件/取消语义 | 不申请全盘权限代替文件选择；S5 |
| R11 [窗口分类](https://developer.android.com/develop/adaptive-apps/guides/use-window-size-classes) | 手机/横屏/分屏可用窗口不同 | 原生按实际窗口适配；网页按原CSS约束，工作区不双重导航 | dp、sp和CSS px分别测量，不按UA或型号硬编码尺寸 |
| R12 [Android Keystore](https://developer.android.com/privacy-and-security/keystore) | 原生保存可重用凭据 | 平台密钥保护、最小持久化和备份排除，使用成熟实现 | 不把密钥“不可导出”当所有数据绝对安全，不自创密码算法 |
| R13 [BLE](https://developer.android.com/develop/connectivity/bluetooth/ble/ble-overview) | 近距离少量数据、需独立权限与协议 | 仅保留发现/辅助配网的可选方向 | 不用于大规模权重/轨迹传输；不在首版强制开启 |
| R14 [本地WebView资产](https://developer.android.com/reference/androidx/webkit/WebViewAssetLoader) | 需要内置说明或将来离线页面 | 内置非科研说明可使用受控资产来源 | 不因此复制整套工作台或绕过跨源/授权；离线执行另评估 |

## 技术路线比较

| 方案 | 优点 | 当前取舍 |
|---|---|---|
| Kotlin原生连接管理＋现有WebView工作区 | 沿用科研与UI资产，可接系统生命周期、扫码和文件 | 推荐；条件是通过真实WebView、网络策略、存储隔离与接口验证 |
| 全原生重写观测台及推理 | 控件和绘制全部原生可控 | 首版不采用；计算/评分/导出和双平台页面将有较大重复与回归面 |
| Flutter等跨平台重写 | 多平台共享原生外壳 | 当前仅Android且已有工作台，暂无引入第二套运行/绘图体系的必要 |
| 仅网页快捷方式/PWA/TWA包装 | 工程入口较少 | 不能单凭包装解决同机热点、厂商生命周期、文件和身份管理；保留浏览器作为已有回退 |

## 决策与后果

ADR-ANDROID-01：规划采用原生外壳与复用工作区；不是承诺无需修改任何共享页面，也不是授权重写全部科研逻辑。若S1–S6验证失败，回到具体根因，按影响矩阵修订最小方案。

ADR-ANDROID-02：首版优先Wi-Fi/AP/同网与现有B端；BLE、异地设备隧道、后台保活和商店上架不作为隐含依赖。

ADR-ANDROID-03：App身份、设备会话、服务器授权、物理设备、IP和任务归属分别建模；同IP不同板、App重装和旧共享任务不通过猜测迁移。

ADR-ANDROID-04：本分支只增加规划文档，产品版本、构建与发布资产不变。实施前再按新组件建立Android版本/签名/CI，不以修改统一latest或重发所有EXE实现APK发布。

适用经验归并现有EXP-001/002/003/004/005/006/007/011；未新增全局强制规则编号，也未把本次技术选择提升为所有项目默认。完整需求、控件与验收项以总体规划AND-01～22为准。
