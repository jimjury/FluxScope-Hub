# Android App

本工程按 [App 规划](../docs/ANDROID_APP_PLAN_CN.md)实现。用户于 2027-01-01 明确授权合并 main 并正式发布；已正式发布独立 Android V0.1.0，正式包名、长期签名、实际正式 APK 模拟器门禁和发布方式见 [发布与维护](../docs/ANDROID_APP_RELEASE_CN.md)。已通过的软件证据和完整未验范围见 [实施记录](../docs/ANDROID_APP_IMPLEMENTATION_CN.md)，不把正式发布等同全部实机验收通过。

## 已有入口

- 设备：手输地址、设备热点码/网页码、系统确认添加 Wi-Fi、有界 NSD 发现、设备密码登录、完整设备身份核对、最近设备。
- 观测：进入设备原观测台/资源库，或 HTTPS 服务器原工作区/云端推理；不复制计算内核和科学资源。
- 档案：进入对应设备/服务器原档案工作区；搜索、卡片/列表、回放沿原网页。尚不是跨设备原生汇总目录。
- 设置：HTTPS 服务器、一次性申请/人工批准/领取、资源与推理独立授权、版本和 WebView 能力诊断。

进入原工作区后隐藏原生导航，系统返回退出；不叠加第二套工作台导航。文件由 Android 文档选择器处理，导出先暂存、分块校验、再选择位置、写入并读回核对，不把取消当作成功。

## 当前必要限制

1. 用户已明确授权在本分支验证动态设备 HTTP，平台配置相应允许 HTTP；应用设备入口仍限制私有/链路本地 IPv4 或 FluxScope 域名，并对实际 DNS 地址做检查。工作区当前只接受核验后的数字 IPv4，以避免 WebView 写请求的域名重新解析风险；mDNS 可探测/登录，但进入工作区须改用发现到的 IPv4。设备 GET 受限加载、逐次主文档身份复核、CSP/Worker/重定向负面测试在验收中，未标完整通过。B 端始终严格 HTTPS，不忽略证书。参见 [网络方案与授权](../docs/design-records/2026-12-31-android-lan-http-decision.md)。
2. 服务器必须为系统信任的 HTTPS。WebView 必须实际提供 `MULTI_PROFILE`、`WEB_MESSAGE_LISTENER`、`DOCUMENT_START_SCRIPT`；能力不足时停止进入工作区，不回退到共享会话。
3. 正式包名为 `com.fluxscope.android`，采用固定长期证书；开发包仍采用 `com.fluxscope.android.preview`、开发签名与 `-dev` 版本。云端每个全新运行器的开发证书可能不同，后续预览未必可覆盖安装；正式应用也不会自动继承此预览的私有存储。先导出结果，再迁移，不直接卸载有唯一记录的旧包。
4. 不承诺本机计算在锁屏或系统回收后继续。离开时暂停显示；renderer 退出需要明确重开；服务器任务不因退出 App 而取消。
5. Android 模拟器不能证明手机热点路由、厂商 WebView、相机扫码及实体 ESP32/SD/OTA 全链路通过。当前完整结果见实施记录，不以成功构建代替验收。

## 构建与测试

Android 9/API 28 为编译最低系统声明，尚未冻结支持清单；target 37、compile 37.2。JDK 21、Gradle Wrapper 9.6.0（校验分发 SHA256）、AGP 9.4.0。锁定的库版本见 Gradle 文件。安装 SDK 后以 `ANDROID_HOME` 或不入库的 `local.properties` 指定路径。

```sh
cd android
./gradlew testDebugUnitTest lintDebug assembleDebug assembleDebugAndroidTest
./gradlew connectedDebugAndroidTest
```

Windows 使用 `gradlew.bat`。本机代理、绝对路径、SDK、缓存、AVD、签名密钥和 APK 不提交源码。

[GitHub 云端模拟器工作流](../.github/workflows/android-app-preview.yml)仅在独立实施分支 Android 相关文件变化时或手动运行；权限仅 `contents: read`，固定第三方 Action 提交，不使用服务凭据或私有科研数据，不触发固件/EXE 发布。Ubuntu 临时运行器使用 KVM，运行 Android 15/Google APIs x86_64 模拟器，归档开发 APK、测试结果、WebView 版本、截图、源码 SHA 和 APK SHA256，保留 14 天。

通过 GitHub Actions 对应运行的 Artifacts 下载 `android-preview-运行号`；开发 APK 为 `app-debug.apk`，仪器测试 APK 不需要给普通用户安装。最终是否可交付以该次运行结果和实施记录为准。

正式 APK 从 [Android 独立 Release](https://github.com/jimjury/FluxScope-Hub/releases?q=android-v)下载；核对 android-release-manifest.json 与 SHA256SUMS.txt。GitHub Actions 的 app-debug.apk 仍是开发包，不能替代正式发布资产。正式源码构建：`./gradlew -PfluxscopeTestBuildType=release testReleaseUnitTest lintRelease assembleRelease assembleReleaseAndroidTest`；生成的 unsigned 产物须由维护者在本机签名。私钥、密码和正式同签名测试 APK 不得公开。
