# Android V0.1.0 发布与维护

用户于 2027-01-01 明确要求合并 main 并正式发布，替代此前“仅独立分支、仅预览”的发布范围限制；已记录的硬件/功能未验范围继续如实保留。

正式包名 `com.fluxscope.android`，版本源 `android/VERSION`，首版 V0.1.0 / versionCode 1；开发包仍带 `.preview`，两者私有存储不自动共享。正式包使用 Release/R8、关闭调试及 WebView 调试；生产密钥仅本机保存，公开证书 SHA256 固定在 `android/signing-certificate.sha256`。丢失密钥会影响后续覆盖升级，应由仓库维护者保留离线可恢复备份，不上传私钥/密码。

## 发布链

1. 候选分支完成单元、Lint、Release/R8 和仪器包构建，合并前复核 main 与适用 CI；不修改固件/EXE/服务器资产或稳定索引。
2. 合并 main 后从精确 main 提交重新构建 unsigned Release APK 与对应仪器包，在本机签名并验证包名、版本、非调试标记、对齐和证书。只把签名 APK 与公开元数据放入未公开 Android Release 草稿，不上传密钥。
3. 手动触发 `.github/workflows/android-app-release.yml`，仅允许 main。云端先核对草稿、源码 SHA、固定证书、正式/测试 APK 的字节与散列，再执行 38 项 Release JVM、Lint 和实际正式 APK 的 7 项 Android 15 集成测试；仪器包只在临时运行器安装。
4. 成功后再次核对 main 未移动，删除草稿中的生产同签名测试 APK，更新正式验证清单/SHA256，为同一 main 提交保留 vX.Y.Z 源码标签及 android-vX.Y.Z 组件资产标签，最后设置非草稿、非预发布；`make_latest=false` 保留 Hub 既有 latest。已有标签必须指向该提交，禁止覆盖历史；失败保持草稿，不把错误标为成功。
5. 发布后从公开下载入口回读 APK/清单/SHA256，验证实际字节/签名，并复核其余组件稳定指针不变。实际运行和资产校验记录追加到实施记录。

下载入口：[Android 独立版本](https://github.com/jimjury/FluxScope-Hub/releases?q=android-v)。App 设置中也提供该入口；安装与升级由 Android 系统确认，不静默安装。正式包不能直接继承开发包的私有档案，迁移前先导出原结果。当前以 GitHub APK 分发，不代表已上架 Google Play。

## 本版边界

提供设备原生连接/登录、独立工作区与 profile、服务器配对与分权、系统文件读写、原观察台/资源/档案入口和中断恢复；科学网页及 Worker 沿用原项目，不另造近似引擎。已执行软件证据见 [实施记录](ANDROID_APP_IMPLEMENTATION_CN.md)。原生跨设备档案汇总尚未实现；域名可识别，工作区需要局域网数字 IPv4。手机热点/AP/NSD/DHCP、厂商 WebView/相机、真实 B 端批准/撤销、实体 ESP32/SD/OTA、全部模型与预处理、全部文件提供方/迁移、辅助功能、整体 App 进程回收及长期性能仍未完整验收。

参考：[Android 正式签名与密钥维护](https://developer.android.com/studio/publish/app-signing)、[非 debug 目标仪器测试](https://developer.android.com/build/gradle-tips)。查阅日期：2027-01-01。密钥有效期至少覆盖 25 年；本次独立密钥有效期 30 年，后续沿用同一证书。
