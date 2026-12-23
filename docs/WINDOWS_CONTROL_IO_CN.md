# Windows云端控制文件并发修复

日期：2026-12-23。作用范围为共享服务源码，ESP32固件、Manager V1.2.6、PC／Flasher V1.2.3二进制及私有SD资源包均不重发。

## 已确认的故障

实际ESP32网页发起的云端长任务在收到停止后，于9643／22119点返回failed。用户提供的栈为runtime/app/worker.py读取control.json，经runtime/app/storage.py的read_json抛出PermissionError。Windows本机使用原存储实现并发读写同一文件，也捕获读方errno13和替换方winerror5。完整私有路径、服务器、令牌和原实验档案不提交仓库。

Windows文件替换与共享句柄可能冲突，不能据此让用户更改整台电脑权限，也不能将访问失败当作空控制文件继续执行。2026-12-23核对[Microsoft文件移动与替换说明](https://learn.microsoft.com/en-us/windows/win32/fileio/moving-and-replacing-files)及[CreateFile共享模式](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilea)。采用允许原子替换的共享读取与有界重试；没有更改ACL、关闭安全软件或改为直接覆盖JSON。

首版有界重试在本机及PR测试通过，但主支Windows Server压力测试仍捕获一次PermissionError，源码索引未推进。此失败保留在[流水线](https://github.com/jimjury/FluxScope-Hub/actions/runs/51240868341)，补充处理持续读取句柄阻塞替换的机制，不重跑掩盖失败。

## 修复与独立预期

- 读取直接打开文件，缺失时保留原default语义，取消exists与open之间的竞争。只对PermissionError最多尝试7次，总显式等待255ms；持续拒绝、其他I/O错误、损坏JSON仍明确抛出。
- Windows读取使用只读CreateFileW，允许READ／WRITE／DELETE共享；持有旧文件的读取句柄时，写方仍可原子替换路径，读方继续读取完整旧快照，后续读取获得新文件。句柄转交标准库文件对象，关闭路径及构造失败均释放一次。共享标志不授予删除权限、不改ACL；其他系统保持普通只读打开。
- 普通MoveFileEx即使配合DELETE共享也不能替换仍打开的目标；确定性句柄用例已实测捕获此行为。Windows写方使用[FileRenameInfoEx的POSIX替换语义](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ntifs/ns-ntifs-_file_rename_information)，仅申请替换暂存文件本来就需要的DELETE访问。原文件的旧读取继续有效，目标路径直接指向完整新文件。不支持该API的平台或文件系统保留原原子替换及有界失败，不转成直接覆盖。
- 实测Windows的POSIX替换还可替换带只读属性的目标；实现显式检查目标属性并拒绝，以保留原只读目标保护。未申请绕过ACL的访问或忽略安全检查的标志；只读行为与持续权限失败分别回归。
- 原生重命名缓冲按UTF-16字节数构造，并在声明的文件名字节后显式保留NUL；不能依赖分配器后续内存恰好为零。Windows Server／Python3.11的中文及非BMP路径用例保留精确目标名断言。
- 写入先序列化并拒绝NaN，使用同目录独立名称独占创建暂存文件，写完整、flush及fsync后原子替换目标；不同写方不再共用同一个暂存名。替换失败保留旧目标，尽力清理自己的暂存，不覆盖原始异常。
- 不回退为默认stop=false，不伪造interrupted/completed，不自动重提失败任务。任务状态仍由原worker真实处理结果决定。

## 已执行验证

| 环境／证据 | 预期与实际 |
|---|---|
| 本机Windows，首版有界重试的真实文件读写最小复现 | 原实现读写方出现PermissionError；首版在本机500次写入完成、18714次并发读取且异常为0，随后主支压力测试仍失败，故此结果不能替代最终平台验证，也不作为吞吐基准 |
| runtime/tests/test_storage_io.py与tests/test_storage_windows.py | 7项通用用例覆盖BOM／Unicode、缺失与坏JSON区分，瞬时读失败保留真实stop值，持续及非权限错误不隐藏，同一完整暂存重试替换，失败／NaN保留旧文件，两个实际写线程各150次加并发读线程无破损数据，实际读取句柄保持打开时替换，旧快照与新内容及中文／非BMP路径。另2项Windows专属用例覆盖不支持API时关闭源句柄再原子回退、实际只读目标失败且旧文件保留；只读属性仅在隔离夹具设置并恢复。Windows执行全部9项，Linux执行7项适用用例；原生隔离门禁仍要求PASS，不把专属平台跳过混入完整通过 |
| tests/test_source_release.py | 7项通过：服务及支持文件边界、仅文档不触发产品更新、固件／网页／EXE／版本变更拒绝、路径别名、真实Git删除和重命名、非法SHA及符号链接拒绝 |
| 云端实际停止复测 | 用户更新源码后，实际ESP32网页单次提交/停止，在7970／22119点返回stopped；再次查询同一终态，无PermissionError。此前失败档案保留，详见V1.2.21实板记录 |

## 更新及发布门禁

使用现有source-stable/release.txt独立源码通道，内容仍是经过验证的main完整提交SHA，不另造更新协议。新的源码发布工作流先执行完整资源／原生worker／浏览器回归及Windows/Linux存储和发布范围测试；再下载当前独立正式固件，验证签名、应用／网页哈希、完整USB镜像、版本及构建身份。只允许服务Python源及必要测试／文档／门禁变化，固件、网页、EXE或版本文件变化必须走相应组件发布，不能越过门禁。只有实际产品源码变化才推进源码索引。

发布完成后，在云端管理器执行源码检测更新并重启服务；也可在服务停止时更新本仓库源码。保留私有library、config、runs、令牌和资源缓存。V1.2.21镜像另由用户同步到原镜像入口；同步确认后再用实际设备执行一次OTA、完整目录速度和运行中停止复测。未变EXE、原SD资源不必重新下载安装。

本问题已由AGENTS.md既有并发状态、明确失败、证据及组件最小发布规则覆盖，不追加重复总约束。
