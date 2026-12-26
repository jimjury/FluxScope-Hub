# QR-ACCESS-20261226：Android双网络扫码访问

状态：候选；基线main/source-stable `4e4de22ebea2511b2123a1c45f61c751eb4615a7`。组件仅ESP32固件及内置门户，下一PATCH为V1.2.28；EXE、服务源码、科研计算及分区不变。用户明确选择同时支持同一Wi-Fi/手机热点和ESP32自身热点。

## 需求、依据与取舍

| ID | 目标及原状态 | 方案及独立预期 |
|---|---|---|
| Q1 | 无需手输当前无线地址；地址随DHCP变化 | 已授权只读接口返回当前STA/AP地址；同网码只编码当前IPv4的/mobile.html；断网、无效响应、后台、超时移除旧码 |
| Q2 | 新手机尚未连接网络 | 设备热点分两个步骤：标准WIFI码、设备网页URL码；显示SSID/热点密码和手动地址，不承诺一次扫描同时联网和跳转 |
| Q3 | 多手机访问不互踢；原全局session被新登录覆盖 | 最多8个独立一小时会话；有空位/过期槽才接受新会话，满时503不淘汰现有用户；本人续登仅替换本人会话，USB重置和重启全部失效 |
| Q4 | 桌面与Android易扫描、可操作 | 首页及网络管理真实链接；同网/AP切换，四模块白色静区、黑白SVG；二维码本地生成，刷新/复制复用图标与命中尺寸；无二维码依赖仍保留真实可复制地址 |

研究日期2026-12-26：
- [Android Wi-Fi分享](https://support.google.com/android/answer/9075847)：扫码联网需系统确认；采用两步和手动后备，不伪造网页可直接控制系统网络。
- [ZXing Barcode Contents](https://github.com/zxing/zxing/wiki/Barcode-Contents)：采用WIFI内容转义格式；不把网页URL与Wi-Fi配置拼成一个非标准码。
- [Espressif AP/STA共存](https://docs.espressif.com/projects/esp-faq/en/latest/software-framework/wifi.html)：复用现有APSTA与两客户端热点配置，不增加路由/NAPT/公网设备控制。
- [Espressif captive portal](https://github.com/espressif/esp-idf/tree/master/examples/protocols/http_server/captive_portal)：本轮不引入DNS重定向或系统强制弹窗，二维码入口足够达成本次目标且不改变既有网络边界。
- [QR编码实现](https://github.com/kazuhikoarase/qrcode-generator/tree/master/js)：复用MIT库，原始qrcode.js Git blob `df13f829bf41f36b82f0ed85751ed3b4c39cfeb8`；源码和完整许可证离线打包，不增加框架/CDN/字体。仅编码本设备ASCII热点信息和IPv4 URL；不引入Unicode网络名承诺。

## 关联影响矩阵

| 范围 | 处理及理由 | 验证 |
|---|---|---|
| 分享数据契约、AP/STA状态 | 新增/api/mobile/share，沿现有USB或设备会话授权、Host/Origin、no-store；只含本设备热点凭据/地址，无设备登录密码及云端令牌 | 真实C地址函数+路由准入检查；构造HTTP正常、503、403、离线及乱序 |
| 登录/设密/重置/持久化 | 修改RAM会话表，既有NVS密码键、最短长度、限速、AP首次设密不变；不修改AP连接数及权限能力 | mobile_access_host原断言保留，新增双会话/满/续期/过期回收/重置 |
| 门户首页/网络/新页面 | 新增真实链接，二维码按当前网络动态显示；页面不持久保存密码或二维码 | 浏览器实际入口、解码PNG、复制、切换、缺库与重试 |
| 打包/缓存/双USB | 新增离线JS/CSS/HTML/许可证由stage_web自动打包和指纹化 | 阶段网页与候选BIN构建，应用和网页同版本同提交 |
| 观测台、云端、SD与推理 | 仅回归原移动认证与门户消费，不改资源对应、计算、数据或任务状态 | 既有回归；设备现场另验 |
| EXE/共享服务器/签名协议 | 不修改或重新发布；二维码不带登录令牌，不增加匿名访问或无线无签名入口 | 组件差异检查；分区/公钥不变 |

## 验收与边界

tests/qr_access_browser.py以构造设备HTTP状态驱动真实页面，通过ZXing独立解码实际截图；覆盖六宽度、实际CSS 200%缩放、触控入口、横竖屏及桌面往返、复制、断网/地址变化、延迟旧响应、503重试、依赖失败后备和403登录落地。tests/mobile_access_host.py运行真实C函数的HTTP/NVS/时钟桩；不冒充无线、设备闪存或Android相机实测。浏览器/构建结果和失败闭环见V1.2.28检查点。

现场需验证各Android相机的WIFI码识别与系统确认、无互联网保持连接、手机热点客户端隔离、两部手机登录、真实IP变化及ESP32内存。网络隔离不能由二维码绕过；不以mDNS作为唯一入口，不自动扩充网络权限。

经验沿用EXP-004/005/006/011与AGENTS第1/2/3/4/5节：完整链路、旧响应隔离、状态与权限独立、真实解码和产物验收；本次具体两个步骤及8会话是产品实现，不升级为跨项目固定规则。
