# FluxScope 微信小程序开发候选

本目录是已纳入主支源码的小程序基础候选工程，尚未上传或上架微信。完整范围、研究与后续实现见 [总体规划](../docs/MINIPROGRAM_PLAN_CN.md) 和 [验收断点](../docs/MINIPROGRAM_CHECKPOINT_CN.md)。候选不是正式版，不含固件或 APK，不改变已有 B 端服务。

当前四页：设备连接/设备密码登录、资源目录/分页/卡片列表/详情、任务历史/状态/确认终止、服务器识别/邀请码配对/双 scope 授权。真实接口与显式合成演示分开；没有实现完整轨迹、新任务提交、SD读写、蓝牙或自动配网，不会出现这些失效按钮。

## 开发与检查

Node >=20；运行时无第三方依赖。

```text
cd miniprogram
npm test
npm run check
npm run preview
```

浏览器打开输出的 loopback 地址。辅助预览从同一 WXML、WXSS、Page 和控制器运行，在屏幕上标明合成数据；它不是微信运行时，也不连接生产服务。第一次选择“授权→进入演示”并确认后，合成服务器及两类合成权限立即可用，可直接查询资源/任务；配对流程仍可单独检查。演示传输器不会调用真实 wx.request。设备页用默认私网地址和任意合规示例密码测试。

微信开发者工具导入本目录，miniprogramRoot 为 `src/`。`project.config.json` 的 touristappid 是明确占位，**本机工具已拒绝该占位自动化**；填写自己的实际 AppID 后再本地编译，保持 `urlCheck:true`，在平台后台设置自己的 HTTPS 合法请求域名。不提交 AppSecret、令牌、真实私有地址或 `project.private.config.json`。本次未上传、未提审、未发布。

Windows 已安装微信开发者工具时可运行 `node scripts/native-compile.js "工具安装目录/resources/app.asar.unpacked/node_modules/wcc-exec"` 检查模板/样式语法；这是离线原生编译器检查，不能替代真实微信交互。

## 真实连接与权限

先在 Android 系统中连接 ESP32 热点，或与设备同一 Wi-Fi；填入真实私网 IPv4/扫描设备网页地址码，连接后再输入设备密码。手机自己的热点可能存在隔离，失败时换上述拓扑。首次设置设备密码仅允许设备 AP，且必须确认。

服务器必须是自己信任且微信允许的 HTTPS 域名。先识别、核对 project/revision，再在原 Manager 生成邀请码；小程序申请配对，在 Manager 批准后手动检查批准，支持仅资源/仅推理权限。已有用户可分别输入独立令牌。令牌、claim_secret、设备 Cookie 只留内存；清授权/切模式/重启需要重登，不会停止服务端任务。为终止任务必须单独确认，取消或离开页面不终止。

证据目录：`reports/miniprogram-20270101/`。本候选不承诺未经实际测试的 Android 微信、扫码、同网段 HTTP、自动重定向、Cookie、域名资质、后台回收或硬件能力。SDK 重定向行为是正式发布门禁，当前不要输入非本人控制的服务器地址。

图标使用本地透明 PNG；原始矢量与生成清单在 `scripts/icon-definitions.json`、`scripts/icon-assets.json`。需要重新生成时，在独立的 Playwright Python 环境执行 `scripts/build-icons.py`，不要给生产训练环境安装依赖。加载图形仅替换当前操作的图标，不扩大按钮。

本轮控件、状态及原生输入限制见 [专项记录](../reports/miniprogram-20270101-controls-audit/ACCEPTANCE_CN.md)。

后续[原生复核](../reports/miniprogram-20270101-native-recheck/ACCEPTANCE_CN.md)已在获授权的本地微信测试号中完成44项，补齐卡片/列表和终止刷新等主要链路。仍有8项实际鼠标交互/末段检查受窗口激活故障阻断，不是全部原生验收通过。本地测试AppID仅用于本机，不应提交；项目占位AppID不能用于普通导入，须在导入时选择自己的测试号或有效AppID，不需要AppSecret。

本次主支整合和测试边界见[整合记录](../docs/MINIPROGRAM_MAIN_INTEGRATION_CN.md)。历史报告中的“未合并main”描述对应当时阶段，不代表当前源码所在位置。
