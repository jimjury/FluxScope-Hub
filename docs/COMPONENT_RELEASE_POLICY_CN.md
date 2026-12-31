# 独立组件发布规则

当前已实施，操作见[维护手册](OPERATIONS_CN.md)。

| 组件 | 版本源 | 稳定索引 | 校验清单 |
| --- | --- | --- | --- |
| ESP32 | firmware/VERSION | esp32-ota-stable/firmware-release.txt | firmware-usb-manifest.json、已签名 OTA 清单 |
| 管理器 | desktop/versions/manager | manager-stable/release.txt | component-manifest.json |
| 电脑入口 | desktop/versions/pc | pc-stable/release.txt | component-manifest.json |
| 烧录工具 | desktop/versions/flasher | flasher-stable/release.txt | component-manifest.json |
| 服务源码 | 精确 Git 提交 | source-stable/release.txt | 下载后事务性文件摘要收据 |

组件仅按自身改动递增 PATCH。仓库根 VERSION 为历史基础版本，不代表四个组件同步升级。旧版缺少新检测协议时手动下载其完整 EXE，不能把固件 manifest 当作桌面回退索引。发布流程校验完整资产下载回读及 SHA256，不把生成文件当作发布成功。

桌面构建写入与程序一致的 Windows 文件版本、构建提交；三个工具启动后登记运行版本。源码部署后服务报告固定的启动提交、代码摘要和实例。管理器分别展示磁盘版本和运行身份。

源码稳定索引由源码发布门禁推进：完整回归、Windows/Linux 存储测试、维护故障测试、三类打包 EXE 回调，以及未改变的正式固件资产验证全部通过后才发布。源码门禁默认拒绝桌面/固件变更；仅在该联合门禁显式启用 desktop-tested 时允许已验证的桌面维护文件。固件源码、设备网页等仍需自己的组件发布。桌面发布器不再顺带推进源码索引，避免跳过源码验证。

主分支发布前验证候选分支，发布期间核对 main 精确提交，避免旧任务覆盖新稳定索引。发现失败保留证据并修复，不能删除断言或将未测试项目改写为通过。[历史方案](history/README.md)只作追溯。
