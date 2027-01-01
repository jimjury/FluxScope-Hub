# Android V0.1.0 发布与维护

已正式发布：[Android V0.1.0](https://github.com/jimjury/FluxScope-Hub/releases/tag/android-v0.1.0)。发布源为当时 main 的 `181bc78474f906cbf25c8d2dffbd9114e0acf01f`；[正式 APK 软件门禁](https://github.com/jimjury/FluxScope-Hub/actions/runs/53082986863)（步骤 1～9）全部成功。此运行的自动发布步骤因未公开草稿的标签 REST 查询返回 404 而失败，随后维护者调用按草稿 ID 完成发布，未绕过任何软件测试；后续工作流已改为从可见草稿列表核对 ID。公开 APK 3,282,596 字节，SHA256 `291e1fda9bc3a7bfd3e03c3d86d49bfe021727a29895e2b764766208afedc894`；发布后公开下载回读、签名和清单核对通过，其余组件稳定指针及 Hub latest 未变化。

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

### 正式包优化与仪器测试的接口边界

首次正式签名包云端验收（53078634482）安装、38 项 Release JVM 和 Lint 通过，但测试 runner 启动因 `androidx.tracing.Trace` 被 R8 移除而失败，业务仪器测试未执行，Release 保持草稿。Debug 通过不能替代正式 APK 验收。

以 Release 编译后的原始 classfile 和 Lint 的 package 运行依赖图为输入，用 SDK R8 TraceReferences 推导测试实际引用的 424 个类及成员，保存为 `android/app/release-test-abi.pro`。这些精确保留规则无条件用于最终交付 Release，避免测试特制包；R8 和资源收缩继续开启，无整个包通配保留。更换测试或依赖后，先构建 Release JVM/Lint/仪器 APK，再运行 `python android/tools/generate_release_test_abi.py --output-dir <本地临时目录>`（设置 ANDROID_HOME/JAVA_HOME），审查生成规则后更新。分析诊断包含旧 JUnit3/JavaBeans 和反糖化前的 JDK 引用；不因此放宽生产缺失依赖检查。

正式模拟器先独立冷启动并确认进程存活，再执行仪器测试；测试 APK 只在私有草稿阶段使用，通过后删除。

后续正式包冷启动暴露 `IllegalAccessError`：`CollectionsKt__IterablesKt` 与 `StringsKt__IndentKt` 保留原包内可见性，其子类被重打包到不同包。DEX 全量结构检查确认两处非法父类关系。TraceReferences 的精确规则增加 `allowaccessmodification`，允许 R8 合法拓宽这些接口及类的可见性，仍保留名称和引用成员、不关闭优化。生成器同步输出该修饰符；本机重新检查全部 DEX 的父类/接口可见性，再交付同签名正式模拟器。冷启动单独检查 crash buffer，避免进程自动重启造成假存活。依据：https://developer.android.com/topic/performance/app-optimization/add-keep-rules 。
