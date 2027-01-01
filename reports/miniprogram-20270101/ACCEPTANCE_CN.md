# FluxScope 微信小程序候选：验收与交付记录

日期：2027-01-01（Asia/Shanghai）。**交付类型：独立分支开发候选，不是正式小程序。**

## 提交与范围

- 源基线 main：`720685cdc2ce3b3e126c10d2c8349cf4c39890a7`。
- 规划提交：`9378155b5699f1f116ee312d988250a0ae96a331`。
- 实现与测试源码提交：`c75e543d7b7be2d7e2790e87120514220ee7b8fc`，tree `60c727dfc503a25c15d0ac639fb99459d7db2c5d`。
- 分支：[feat/wechat-miniprogram-20270101](https://github.com/jimjury/FluxScope-Hub/tree/feat/wechat-miniprogram-20270101)。[总体规划](../../docs/MINIPROGRAM_PLAN_CN.md)、[研究取舍](../../docs/design-records/2027-01-01-miniprogram-research.md)、[恢复断点](../../docs/MINIPROGRAM_CHECKPOINT_CN.md)、[工程说明](../../miniprogram/README.md)。
- 既有组件版本不变：固件1.2.43、Manager1.2.17、PC1.2.6、Flasher1.2.11。没有构建或替换这些产物，没有改生产服务配置/令牌/资源/任务，没有向 main 合并或发布。

当前可执行功能：四原生页、实际设备与 B 端接口适配、双授权隔离、首次配对批准、目录分页/视图/详情、任务历史/状态/确认终止、取消/代次隔离、显式合成演示。当前未实现：完整轨迹、文件导入导出、创建新推理任务、资源实验自动关联、SD读写、mDNS、Wi-Fi配网、BLE。这些已有完整计划，未放占位按钮，也未标为通过。

## 环境与测试层级

Windows 虚拟机；Node v26.13.1；Python 标准解释器用于已有网关隔离链，既有独立 browser-validation-env 用于 Playwright/已安装 Google Chrome。没有在训练环境安装依赖。微信开发者工具安装路径中的 WCC/WCSC 用于模板/样式语法编译。预览 HTTP 只监听127.0.0.1:8819，不是公网部署。

真实隔离集成：启动既有 ReadServer + Registry，临时端口/SQLite/合成目录，没有真实训练数据、权重或任务。五个相关生产源文件的本地原始字节与 main Git blob SHA 全部一致（[GATEWAY_SOURCE.json](GATEWAY_SOURCE.json)）。测试 transport 将固定测试域名映射到这个 loopback 端口，**不验证 HTTPS/TLS、Funnel、微信合法域名或 wx.request**。没有启动推理后端或模型。

浏览器预览：同一 WXML、WXSS、Page 与 Client，经开发专用 DOM 适配器和显式 fixture 运行；页面持续标明合成模式。它不是微信/Android 运行时，不能替代原生字体、路由、Canvas、网络权限或设备验收。

## 实际结果

下表按不同证据类别分别计数，不把重叠检查相加冒充功能覆盖率。

| 验证类别 | 结果 | 范围与证据 |
|---|---|---|
| Node 控制器/页面行为 | **26通过，0失败/跳过** | 原始 TAP：[node-behaviour.txt](node-behaviour.txt)；含正确/错误输入、设备首设前置/登录复核、密钥隔离、单scope配对、分页、取消/重复/旧响应/旧确认/换客户端缓存 |
| 真实隔离网关集成链 | **1通过，0失败** | [gateway-integration.txt](gateway-integration.txt)；health.identity→request→pending→管理批准→仅资源claim→目录原名→缺推理scope本地拒绝→服务器封禁后403 |
| 浏览器辅助交互与几何 | **31检查通过** | [preview-results.json](preview-results.json)；真实点击配对、视图切换/详情、终止取消/确认、设备登录，320/375/680/768/1024/1440四页边界/命中/重叠，200% CSS缩放、触控模拟及无pageerror |
| 原生模板/样式编译 | **WCC与WCSC均退出0** | [native-template-style.txt](native-template-style.txt)；四份WXML与共享/四页WXSS，不等于整个微信应用平台编译或真机通过 |
| 结构与包体内部预算 | **通过** | [structure.txt](structure.txt)；四路由、JSON/JS语法/事件绑定/禁止持久秘密、运行时零第三方依赖；src原始文件共23份、35,647字节，未宣称为正式压缩上传包 |
| 原有文案门禁 | **通过** | [existing-copy.txt](existing-copy.txt)；既有13 HTML、67 UI scripts及桌面标签，未改变原产品文案 |
| 新WXML文案门禁 | **通过** | [new-mini-copy.txt](new-mini-copy.txt)；复用既有CopyParser覆盖四页，并结合动态预览逐页检查必要提示、空/忙/完成/拒绝/确认等 |
| 原生微信自动化 | **受阻** | 实际cli auto返回APPID_ERROR：游客占位touristappid不被本机工具接受；详见下节，不能算通过 |
| Android微信/ESP32/HTTPS资质/真实推理 | **未验证** | 缺项目有效AppID与现场网络/设备/域名登记；本次不以模拟或隔离授权测试代替 |
| 固件/EXE打包发布 | **不适用本次** | 无对应产品变更与发布授权；保留原版本/二进制，不为小程序创建候选而重新发布它们 |

七条可执行验证命令均退出0，原始退出码和耗时见 [validation-summary.json](validation-summary.json)。源码 SHA256 清单见 [source-manifest.json](source-manifest.json)；GitHub原始blob回读校验39份候选文件全部一致，见 [REMOTE_SOURCE_VERIFY.json](REMOTE_SOURCE_VERIFY.json)。

### 视觉证据与边界

浏览器保存26张PNG（六宽度四页24张，200%缩放1张，触控模拟1张），文件名和SHA256记录在 preview-results。图片留在本地候选 `miniprogram/artifacts/`，不把不存在的GitHub图片链接当证据。实际查看了375设备/授权/任务、320资源及1440资源/任务/授权等代表截图；其余宽度以几何/命中/重叠断言和截图记录补充。四页无观测到的横向越界或动作重叠；这不是全部未来内容/平台的保证。卡片和列表高度确有差异，长的SD结构名称限制两行并可打开完整详情，无固定空高卡片。

原生底部tab、系统弹窗和扫码等依赖微信运行时；辅助预览的顶部导航和HTML dialog只是测试适配，不能把浏览器截图说成正式小程序截图。真实辅助功能和Android系统字体缩放仍须验证。

## 缺陷与闭环

| ID | 发现与根因 | 修复/回归 |
|---|---|---|
| MP-D01 | 最初把health身份误读为顶层字段 | 对照main使用identity对象；拒绝顶层仿造响应，真实隔离health链通过 |
| MP-D02 | 配对领取字段和双scope假设不符 | 使用claim_secret，允许仅批准一种scope，pending/approved/错误响应分开；实际Registry单scope授权链通过 |
| MP-D03 | 历史终页游标不是null，而等于total | 校验真实offset/next_offset/total；终页禁用下一页，保留原job身份 |
| MP-D04 | 旧请求/旧确认及新Client计数碰撞可能污染重开页面 | 页面/操作代次、客户端对象身份与scope共同核验；请求取消立即结算；同origin换授权和替换Client回归通过 |
| MP-D05 | 辅助预览适配器把两个相邻插值当一个表达式，隐藏了设备状态文字 | 限制单表达式匹配；增加可见“已登录·设备热点”断言，重新跑全部关联检查并更新截图 |
| MP-D06 | 文案/结构检查脚本动态正则转义、fixture邀请码方法名在首次执行中报错 | 按明确源码修正检查器/测试夹具，保留测试强度，最终结构、真实隔离链通过；没有改生产API迎合测试 |

初次浏览器启动发现缓存中缺默认Playwright Chromium，改用本机已有Chrome channel，不安装到训练环境。原生CLI第一次受到沙盒用户目录写入限制，获准仅启动隔离测试工程后得到实际APPID_ERROR；没有把权限问题掩盖为成功，也没有为游客身份反复重试或关安全门。

## 仍需满足的门禁

1. 有效的项目AppID、主体/类目/隐私声明与可登记的HTTPS合法域名。请在自己机器本地配置，不向聊天或仓库提供AppSecret/令牌。现有Funnel可用不代表微信审核可用。
2. 真正Android微信中验证：设备AP、同路由器、手机热点三种拓扑；Cookie、Host/Origin、微信网络/相机权限、断网/重登、后台回收与恢复；明确测试SDK对302/跨源重定向的行为。当前仅接受自己信任/控制的服务器，不作为正式安全验收通过。
3. 完整结果/图表/新推理/SD等后续增量按规划逐项实现和验收；不能用当前目录与任务监控基础功能代替完整实验平台。
4. 原有Android规划分支保持不变；本次没有创建APK，也不把小程序叫Android原生App。此分支没有合并main、正式上线或承诺硬件全部通过。

## 复现与恢复

`miniprogram/README.md`列出Node、原生模板、辅助预览入口。集成链设置FLUXSCOPE_SOURCE_ROOT为当前仓库根后运行 `node --test tests/gateway.integration.cjs`；浏览器测试使用独立已装Playwright环境运行 `tests/preview_browser.py`（需要预览服务先监听8819）。集成夹具只生成自己的临时目录并在finally清理，不接触生产资源。

关掉辅助预览/开发者工具即可退出候选，既有服务继续。此次是一次性调度任务，交付后删除调度，不自动重复开发或发布。
