# Windows云端控制文件并发修复

日期：2026-12-23。作用范围为共享服务源码，ESP32固件、Manager V1.2.6、PC／Flasher V1.2.3二进制及私有SD资源包均不重发。

## 已确认的故障

实际ESP32网页发起的云端长任务在收到停止后，于9643／22119点返回failed。用户提供的栈为runtime/app/worker.py读取control.json，经runtime/app/storage.py的read_json抛出PermissionError。Windows本机使用原存储实现并发读写同一文件，也捕获读方errno13和替换方winerror5。完整私有路径、服务器、令牌和原实验档案不提交仓库。

Windows文件替换与共享句柄可能短时冲突，不能据此让用户更改整台电脑权限，也不能将访问失败当作空控制文件继续执行。2026-12-23核对[Microsoft文件移动与替换说明](https://learn.microsoft.com/en-us/windows/win32/fileio/moving-and-replacing-files)及[CreateFile共享模式](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilea)。采用保留原子替换的有界重试；没有更改ACL、关闭安全软件或改为直接覆盖JSON。

## 修复与独立预期

- 读取直接打开文件，缺失时保留原default语义，取消exists与open之间的竞争。只对PermissionError最多尝试7次，总显式等待255ms；持续拒绝、其他I/O错误、损坏JSON仍明确抛出。
- 写入先序列化并拒绝NaN，使用同目录独立名称独占创建暂存文件，写完整、flush及fsync后原子替换目标；不同写方不再共用同一个暂存名。替换失败保留旧目标，尽力清理自己的暂存，不覆盖原始异常。
- 不回退为默认stop=false，不伪造interrupted/completed，不自动重提失败任务。任务状态仍由原worker真实处理结果决定。

## 已执行验证

| 环境／证据 | 预期与实际 |
|---|---|
| 本机Windows，真实文件读写最小复现 | 原实现读写方出现PermissionError；修复后500次写入完成，18714次并发读取，读写异常均为0。此数据是该次复现结果，不代表吞吐基准 |
| runtime/tests/test_storage_io.py | 6项通过：BOM／Unicode、缺失与坏JSON区分，瞬时读失败保留真实stop值，持续及非权限错误不隐藏，同一完整暂存重试替换，失败／NaN保留旧文件，两个实际写线程各150次加并发读线程无破损数据 |
| tests/test_source_release.py | 7项通过：服务及支持文件边界、仅文档不触发产品更新、固件／网页／EXE／版本变更拒绝、路径别名、真实Git删除和重命名、非法SHA及符号链接拒绝 |
| 云端实际停止复测 | 待用户更新云端源码并重启服务；此前真实失败保持为失败，不能由本机结果替代 |

## 更新及发布门禁

使用现有source-stable/release.txt独立源码通道，内容仍是经过验证的main完整提交SHA，不另造更新协议。新的源码发布工作流先执行完整资源／原生worker／浏览器回归及Windows/Linux存储和发布范围测试；再下载当前独立正式固件，验证签名、应用／网页哈希、完整USB镜像、版本及构建身份。只允许服务Python源及必要测试／文档／门禁变化，固件、网页、EXE或版本文件变化必须走相应组件发布，不能越过门禁。只有实际产品源码变化才推进源码索引。

发布完成后，在云端管理器执行源码检测更新并重启服务；也可在服务停止时更新本仓库源码。保留私有library、config、runs、令牌和资源缓存。V1.2.21镜像另由用户同步到原镜像入口；同步确认后再用实际设备执行一次OTA、完整目录速度和运行中停止复测。未变EXE、原SD资源不必重新下载安装。

本问题已由AGENTS.md既有并发状态、明确失败、证据及组件最小发布规则覆盖，不追加重复总约束。
