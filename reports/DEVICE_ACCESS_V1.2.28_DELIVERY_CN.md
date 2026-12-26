# ESP32 V1.2.28 交付验收记录

正式发布固件V1.2.28，上一有效版本V1.2.27。合并PR [#42](https://github.com/jimjury/FluxScope-Hub/pull/42)，正式源码/构建提交 `41911c19c4d7a1184ee1e0fa1c21a2980e5bd662`；候选提交 `eee3c39f030554024e522b2c4151b015e7d404c9`，候选及正式构建源码树 `eb03b3664a7fe99379d497ee879b98ed420e4b72` 一致。发布日期：2026-12-26T16:02:47.968553+08:00。

[正式固件及签名资产](https://github.com/jimjury/FluxScope-Hub/releases/tag/hub-fw-1.2.28)。仅固件及内置网页发布；Manager V1.2.7、PC/Flasher V1.2.4与科研资产不变，未重新分发EXE。生产资源服务沿用原已部署源码，未中断推理任务。

## 用户要求、实现与验收

| ID | 要求、操作与独立预期 | 实际结果/证据 |
|---|---|---|
| Q1–Q2 | 首页/网络管理进入扫码访问；同网URL码及热点WIFI码分别指向当前配置，不包含登录或云令牌 | 三浏览器实际PNG独立ZXing解码通过；覆盖六宽度、缺库后备、地址变化、断线、失败与旧响应；正式打包网页Chromium/WebKit复验通过 |
| Q3–Q4 | 原密码登录，多浏览器会话独立；过期回到正常登录；扫码不越过隔离网络 | 原mobile_access真实C及手机浏览器回归通过；Android相机/热点隔离需现场实测 |
| D1 | USB电脑进入连接设备，分别查看本AP驱动关联与有效网页会话；未知IP不能猜MAC | 真实C+SDK/DHCP桩覆盖未知/重复IP；浏览器三分类、详情和长标识通过；会话不冒充物理手机数 |
| D2 | 确认后退出单会话/断开指定MAC；取消/叉号/Esc无修改 | 实际C路由、浏览器完整操作链通过；旧会话ID、重连编号、复用AID与AID0保护通过 |
| D3 | 加入阻止名单先保存再断开，重启保留；解除不自动连接 | 实际C+NVS桩覆盖保存、初始化恢复、写入/提交/回滚失败、损坏、16项容量、部分成功和关联后执行；硬件掉电仍待实测 |
| D4 | 列表及写操作必须真正USB本地接口；保持USB恢复 | 实际C路由使用真正cJSON验证无线/伪Host/越权/Origin/确认字段/OTA忙碌；USB明确重置只改该名单；无线页面仅显示USB操作说明 |
| D5 | 失败禁止旧列表操作，显式刷新恢复；详情、焦点、标签和后台科研任务保留 | 构造延迟/失败、重复操作、过期目标；浏览器真实入口、鼠标/键盘/触控、六宽度及200%缩放通过；截图人工复核 |
| A1 | 同提交同版本双USB应用与网页，分区与信任链不变 | 正式8资产GitHub摘要/长度、USB镜像内应用、102文件网页及指纹/gzip、签名/哈希/内嵌公钥与原分区验证通过 |
| A2 | 更新本地镜像并继续公网OTA访问 | 本地/公网五文件逐一200、字节哈希及ECDSA验证通过；同一服务实例；无令牌资源401、真实令牌资源200 |

方法边界：C宿主运行产品真实策略/会话/路由代码及真实cJSON；ESP-IDF、NVS、时钟和无线关联采用可控桩。浏览器设备状态为明确的HTTP夹具；不是物理ESP32或Android无线实测。原服务科研回归使用其原测试环境，未在现有训练环境安装包。

## 门禁与关联回归

以下统计仅为所列GitHub CI作业，不冒充测试用例总数：通过32，失败0，跳过1；无已知软件阻断。跳过项按PR/组件发布条件执行，未将其计为通过。硬件待验证项另列。

| 工作流 | 作业 | 结果 |
|---|---|---|
| [Chinese manual screenshots and example test](https://github.com/jimjury/FluxScope-Hub/actions/runs/51917295040) | manual | success |
| [V1.2.12 WiFi and mobile validation](https://github.com/jimjury/FluxScope-Hub/actions/runs/51917295049) | campus-host | success |
| [V1.2.12 WiFi and mobile validation](https://github.com/jimjury/FluxScope-Hub/actions/runs/51917295049) | mobile-browser (firefox) | success |
| [V1.2.12 WiFi and mobile validation](https://github.com/jimjury/FluxScope-Hub/actions/runs/51917295049) | mobile-browser (chromium) | success |
| [V1.2.12 WiFi and mobile validation](https://github.com/jimjury/FluxScope-Hub/actions/runs/51917295049) | mobile-browser (webkit) | success |
| [QR mobile access candidate](https://github.com/jimjury/FluxScope-Hub/actions/runs/51917295037) | mobile | success |
| [QR mobile access candidate](https://github.com/jimjury/FluxScope-Hub/actions/runs/51917295037) | regression / resource-tests | success |
| [QR mobile access candidate](https://github.com/jimjury/FluxScope-Hub/actions/runs/51917295037) | firmware / firmware (ncm) | success |
| [QR mobile access candidate](https://github.com/jimjury/FluxScope-Hub/actions/runs/51917295037) | firmware / firmware (rndis) | success |
| [Publish tested Hub release](https://github.com/jimjury/FluxScope-Hub/actions/runs/51917295056) | firmware / firmware (rndis) | success |
| [Publish tested Hub release](https://github.com/jimjury/FluxScope-Hub/actions/runs/51917295056) | windows / windows / build (flasher) | success |
| [Publish tested Hub release](https://github.com/jimjury/FluxScope-Hub/actions/runs/51917295056) | tests / resource-tests | success |
| [Publish tested Hub release](https://github.com/jimjury/FluxScope-Hub/actions/runs/51917295056) | windows / windows / build (manager) | success |
| [Publish tested Hub release](https://github.com/jimjury/FluxScope-Hub/actions/runs/51917295056) | firmware / firmware (ncm) | success |
| [Publish tested Hub release](https://github.com/jimjury/FluxScope-Hub/actions/runs/51917295056) | windows / windows / build (pc) | success |
| [Publish tested Hub release](https://github.com/jimjury/FluxScope-Hub/actions/runs/51917295056) | publish | skipped |
| [ESP32 signed component](https://github.com/jimjury/FluxScope-Hub/actions/runs/51918162131) | mobile-auth | success |
| [ESP32 signed component](https://github.com/jimjury/FluxScope-Hub/actions/runs/51918162131) | sd-validation / sd | success |
| [ESP32 signed component](https://github.com/jimjury/FluxScope-Hub/actions/runs/51918162131) | wifi-mobile-validation / mobile-browser (webkit) | success |
| [ESP32 signed component](https://github.com/jimjury/FluxScope-Hub/actions/runs/51918162131) | legacy-flasher | success |
| [ESP32 signed component](https://github.com/jimjury/FluxScope-Hub/actions/runs/51918162131) | wifi-mobile-validation / mobile-browser (firefox) | success |
| [ESP32 signed component](https://github.com/jimjury/FluxScope-Hub/actions/runs/51918162131) | soh-validation / browser (chromium) | success |
| [ESP32 signed component](https://github.com/jimjury/FluxScope-Hub/actions/runs/51918162131) | wifi-mobile-validation / campus-host | success |
| [ESP32 signed component](https://github.com/jimjury/FluxScope-Hub/actions/runs/51918162131) | soh-validation / browser (firefox) | success |
| [ESP32 signed component](https://github.com/jimjury/FluxScope-Hub/actions/runs/51918162131) | tests / resource-tests | success |
| [ESP32 signed component](https://github.com/jimjury/FluxScope-Hub/actions/runs/51918162131) | firmware / firmware (ncm) | success |
| [ESP32 signed component](https://github.com/jimjury/FluxScope-Hub/actions/runs/51918162131) | firmware / firmware (rndis) | success |
| [ESP32 signed component](https://github.com/jimjury/FluxScope-Hub/actions/runs/51918162131) | wifi-mobile-validation / mobile-browser (chromium) | success |
| [ESP32 signed component](https://github.com/jimjury/FluxScope-Hub/actions/runs/51918162131) | soh-validation / browser (webkit) | success |
| [ESP32 signed component](https://github.com/jimjury/FluxScope-Hub/actions/runs/51918162131) | sign | success |
| [ESP32 signed component](https://github.com/jimjury/FluxScope-Hub/actions/runs/51918162131) | publish | success |
| [ESP32 signed component](https://github.com/jimjury/FluxScope-Hub/actions/runs/51918162131) | verify-published | success |
| [Chinese manual screenshots and example test](https://github.com/jimjury/FluxScope-Hub/actions/runs/51918162111) | manual | success |

覆盖设备管理与扫码、原移动认证、缓存/文案、导航/目录/SD、通用轨迹/SOC/SOH、远程推理/保存与回放、Windows实际打包回调、旧烧录器兼容与正式下载入口。正式发布仅以main构建并执行签名门禁，没有绕过签名或降级保护。

## 修复闭环

保留初次失败并修复：HTTP错误响应发送成功返回ESP_OK的测试前提、SDK缩进告警、选中标签过渡对比度、触控点击大高亮、坏策略被误呈现为空、未知/重复DHCP地址身份歧义、旧MAC事件AID复用。分别回到原场景重测；未关闭编译告警、删除有效断言或用重跑掩盖已知失败。PNG二维码、打包网页和API状态分别独立核对。

## 本地交付与用户验收

- 正式文件：`交付/ESP32-V1.2.28-GitHub正式文件/`，8个正式资产及SHA256SUMS。
- 当前镜像：`firmware/release/`；原镜像备份 `private\updates\firmware-1.2.28-20261226-160224`。旧manifest.json保留旧入口兼容，当前组件依据firmware-usb-manifest.json及ota-manifest.json。
- OTA镜像：`private/ota-mirror/hub-fw-1.2.28/`；旧版本保持不可变可读，Funnel指向原资源网关。
- 本地详细证据：`private/device-access-20261226/` 下candidate-verification、official-verification、gateway-verification、image-installation及源归档对应reports；不把私有令牌、地址、科研记录上传到报告。

用户自行OTA后，从USB设备首页或网络管理打开“连接设备”。用两部Android验证同网/设备热点扫码、独立登录、退出一个会话、热点断开/重连、阻止/解除、重启持久化及USB恢复。只对ESP32自身热点执行网络断开；共享上游Wi-Fi仅可退出网页会话。Android随机MAC可变化，规则不等于永久手机身份；知道共享密码可重新登录。断开/退出不取消服务器科研任务。

未验证：实体Android相机/系统联网提示及客户端隔离、ESP32无线电并发/自动重连、真实NVS掉电与长期内存、实体USB/OTA安装与断电回滚；板子在另一电脑，本机无法执行。软件及正式产物验证通过不等于这些现场项已通过。
