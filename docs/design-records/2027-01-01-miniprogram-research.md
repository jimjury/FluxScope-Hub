# 微信小程序方案：官方规则、开源参考与取舍

日期：2027-01-01（Asia/Shanghai）；基线 main `720685cdc2ce3b3e126c10d2c8349cf4c39890a7`。这是一项新平台设计记录，沿用 AGENTS 和现有 DESIGN_GUIDE/UI_CHANGE_WORKFLOW；不重复新增全局约束，不以未经实测的平台数值改写全局规范。

## 官方来源

本次网页检索器无法打开微信文档，改用直接 HTTPS GET 获取官方页面；八份页面 HTTP 200，抓取记录/原文 SHA256 保存在本机隔离研究目录，交付摘要见 `reports/miniprogram-20270101/RESEARCH_FETCH.json`。只记录规则与链接，不复制大段正文。查阅当日规则仍需在正式提审前复核。

| 来源 | 采纳/适用 | 不采纳/限制 |
|---|---|---|
| [网络规则](https://developers.weixin.qq.com/miniprogram/dev/framework/ability/network.html) | 正式服务 HTTPS 与合法域名；保留平台校验 | 不关闭域名/TLS 校验，不用 Funnel 公网证书推断域名可注册 |
| [局域网与 mDNS](https://developers.weixin.qq.com/miniprogram/dev/framework/ability/mDNS.html) | 同网段非本机 IP 的 HTTP/WS 例外支持原生 API 直连 ESP32 | 不推广为任意 IP/公网 HTTP 访问，不适用于 web-view，不保证热点隔离可穿透 |
| [web-view](https://developers.weixin.qq.com/miniprogram/dev/component/web-view.html) | 认识主体限制、业务域名、通信与页面占用行为 | 不以此包装当前设备 HTTP 固件网页作为默认方案；个人主体限制是真实门禁 |
| [开始发现](https://developers.weixin.qq.com/miniprogram/dev/api/network/mdns/wx.startLocalServiceDiscovery.html) | 以后使用 serviceType、事件生命周期与30秒自动停止；Android 目标 | 不承诺 iOS；发现设备后仍探测身份，不把发现等于批准 |
| [连接 Wi-Fi](https://developers.weixin.qq.com/miniprogram/dev/api/device/wifi/wx.connectWifi.html) | 以后按 Android 版本差异验证网络；首次候选用系统手动连接 | 不把成功回调当密码验证或系统全局已连接；不强制新增 BLE |
| [选择会话文件](https://developers.weixin.qq.com/miniprogram/dev/api/media/image/wx.chooseMessageFile.html) | 后续提供明确“从微信会话导入”入口 | 不宣称任意手机文件选择，不读取任意路径 |
| [分包](https://developers.weixin.qq.com/miniprogram/dev/framework/subpackages/basic.html) | 任务图表按需分包，tab 页留主包，依赖边界明确 | 不把保守项目预算说成平台统一最新上限；正式限额由上传工具核验 |
| [Canvas](https://developers.weixin.qq.com/miniprogram/dev/api/canvas/Canvas.html) | 图表需真实节点尺寸、DPR、销毁/恢复与运行时验证 | 本次只建连接与资源/任务基础工程，不假装已有图表移植 |

补充交叉核对：[微信官方 API 类型](https://github.com/wechat-miniprogram/api-typings) 的 `types/wx/lib.wx.api.d.ts`，只读检索 API 注释与生命周期，不复制大份类型进轻量主包。

## 真实开源项目

全部通过仓库 README、LICENSE 和分支 commit 交叉核验；本候选不复制以下项目源码、不引入运行时依赖。

| 项目与固定提交 | 许可证 | 采用的经验 | 未直接采用原因 |
|---|---|---|---|
| [官方示例](https://github.com/wechat-miniprogram/miniprogram-demo/tree/80d190027983e549c229c34558dce1fe959eda90) | MIT | 原生 Page/Component、能力检测、API 真实反馈、生命周期 | 不导入无关示例、云开发或额外账户依赖 |
| [TDesign 小程序](https://github.com/Tencent/tdesign-miniprogram/tree/7332abe124852869bbfa36864c9c271112221adb) | MIT | 任务分组、输入标签、主次操作、反馈与空状态 | 现阶段原生四页足够，不为少数控件带整套库；后续复杂控件按包体与无障碍再选 |
| [Vant Weapp](https://github.com/youzan/vant-weapp/tree/5856ed6b1bc4fc8e9cdac73e61ebbf0df0be134f) | MIT | 确认取消、列表、加载和状态转换的明确语义 | 不同时混两套组件样式，不复制整套桌面 UI |
| [ECharts 微信适配](https://github.com/ecomfe/echarts-for-weixin/tree/82e6cdfe5347265c04cced222bd6398dcb6eb279) | 适配仓库 BSD-3-Clause；ECharts 引擎另为 Apache-2.0 | 原生 Canvas 接口适配、真实尺寸与 DPR、定制小包 | 当前不直接带全量引擎；下阶段用原结果、多目标、稀疏点做 PoC 后决定；若引入须保留两层许可证，不能混称 MIT/Apache |

## 决策与最小验证

假设 H1：不用 web-view，也能以原生 request 访问同网段 ESP32。官方文档支持规则层面的可行性；代码只接受 RFC1918 地址、Cookie 后复核；**本机无真实 Android/ESP32 同网段，因此实机尚未验证**。不改固件 Origin/鉴权来迎合假设。

假设 H2：现有 B 端无需改协议即可支持独立客户端。源代码核验发现必须读取 health.identity，claim 必须传 claim_secret，批准可只发一个 scope，history 终页 next_offset 为 total；这些已转为候选回归预期，不能用前端自造示例证明兼容。

假设 H3：可先做无运行时依赖的四页基础包。用 Node 行为测试、WCC/WCSC 真实模板编译与共享源码的浏览器辅助预览检验。浏览器预览只证明模拟行为与几何，不是微信或 Android 平台验收。

原生自动化最小验证：已安装微信开发者工具、已登录状态可读；`cli auto` 导入隔离候选时，实际返回 `APPID_ERROR`（touristappid 不存在）。不借用其他 AppID、不改安全设置、不上传。此失败说明需要项目真实 AppID，不说明业务逻辑已经失败或通过；保留日志并继续独立可执行检查。

更新旧方案的触发条件：微信平台能力/域名或主体规则变化、用户实际 AppID 可用、固件 mobile API/服务器独立授权协议变化、真实热点拓扑或图表性能结果与假设不符。先修正对应记录和契约测试，不把单次临时绕过升级为通用设计。
