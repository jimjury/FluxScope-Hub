# OTA 启动回退排查（2026-12-30，进行中）

本记录修正“接收/写入完成即可代表升级完成”的错误判断，暂不宣布 OTA 根因已修复，也不据此重新发布固件。工作分支为 `fix/ota-boot-v1.2.40`；正式 V1.2.39 资产不覆盖。管理器、PC 与烧录器版本不变。

## 已确认的现场

1. 用户云端镜像的五个文件（清单、签名、两种应用、网页包）逐字节匹配正式 V1.2.39；使用既有信任公钥验证签名通过。没有发现镜像混版。
2. 通过原健康页执行一次 OTA，网页写入达到 100%，应用接收达到 100%，进入 `verifying` 后重新连接仍为 V1.2.38；复位原因是 SDK `ESP_RST_PANIC`。采样时间有限，最初不能区分旧更新任务崩溃与新应用启动失败。
3. 用户手动 OTA 后，授权进入下载模式。整片 16 MiB 只读备份 SHA256 为 `81278f4f001e333c8d0ffff43283ea87755dccfd2c4b7a09a0084057abf8c917`，备份与原始日志保存在仓库外，不上传。
4. 两份 OTA 元数据 CRC 正确：`ota_0` 序号 1 / VALID；`ota_1` 序号 2 / ABORTED。备用应用是 V1.2.39，其 1,463,040 字节与正式 RNDIS OTA 应用完全一致。
5. 用固定版本 SPIFFS 库只读挂载备份，在主机离线核对 `b` 槽 153 个文件，全部字节数及 SHA256 匹配正式网页包；NVS 中 `fluxweb/slot_b` 为准确的 `1.2.39:07167967077a96d89c06f90a2ad696b4fe8a5202`。bootloader 与分区表保持不变。
6. 因而能确定新槽曾进入启动验证流程并被回退；不能再把本次失败归为应用未写完或缺少网页。具体异常触发位置仍须日志证实。
7. 用户明确另行授权后，仅把备用 OTA 元数据 4 KiB 扇区从 ABORTED 改为 NEW；有效旧槽不动，读回两扇区逐字节校验通过，保留自动回滚。没有改应用、网页、NVS 或 SD。
8. 切换接口后识别到 WCH COM12，115200 波特率持续采集日志。受控启动明确加载 V1.2.39，完成 USB、联网及 `app_main()`；不打开网页时没有复现异常。约启动后 181332 ms 打印等待确认超时，181572 ms 正常执行回退，随后加载 V1.2.38。240 秒采集没有 panic、assert、abort 或栈溢出，超时回退路径本次通过。因此“新应用一启动必崩溃”不是已经证实的结论。需继续区分请求触发与软重启/原生 USB 连接条件。

## 已修正的软件问题

健康页保留浏览器待确认目标时，设备重启回旧版会清空 RAM 中的 OTA 状态。旧页面一直等待目标并锁定按钮，不能正确结束本次失败。

现连续三次确认两次 GET 返回一致旧版本、设备空闲且无待验证/待安装目标后，结束等待，明确显示未完成，清除本次待确认状态，并按当前状态恢复检查按钮；不会自动发起第二次安装。正常确认、失败、取消、超时及 GET 跨重启的状态也保留原判断。Chromium、Firefox、WebKit 原健康页行为测试与新增回旧版场景均通过。这是软件回归，不代替 ESP32 验收。

## 云端关联验证

镜像同步单元测试 2 项通过。管理器服务生命周期两轮测试通过，包括父进程退出后服务保留、重开复用、显式停止后不隐式恢复、显式重启及五个 OTA 文件不变。该测试模拟冻结父进程环境，不能冒充重新运行已打包 EXE 的全量验收。原 OTA 固件契约检查通过，保持两应用槽、9 MiB 网页分区、签名、SHA256 与回滚。

## 外部资料与证据边界

| 匹配 | 来源 | 适用性与取舍 |
| --- | --- | --- |
| [COMPATIBILITY] | [ESP-IDF v5.5.3 ESP32-S3 OTA 文档](https://docs.espressif.com/projects/esp-idf/en/v5.5.3/esp32s3/api-reference/system/ota.html) | 与 SDK 版本一致；ABORTED 表示新应用在确认前重启。保留确认及回滚，不以强制 VALID 消除症状。 |
| [DEBUGGING] | [ESP-IDF v5.5.3 Fatal Errors](https://docs.espressif.com/projects/esp-idf/en/v5.5.3/esp32s3/api-guides/fatal-errors.html) | 异常原因与调用栈才可定位具体故障；总空闲内存不能证明不存在栈溢出。 |
| [DISCOVERY-ONLY] | [RuView #1893](https://github.com/ruvnet/RuView/issues/1893) | 搜索摘要提示另一个项目在镜像校验时出现 httpd 栈溢出；正文未能通过网页工具访问，且其 ESP-IDF v5.4 / 默认 4 KiB HTTP 栈与本项目不同。不能据此认定本次根因或盲目增大栈。 |
| [DEBUGGING] | [Espressif #16092](https://github.com/espressif/esp-idf/issues/16092) | Windows 串口读 Flash 时出现相同 `Corrupt data` 报错，工单已关闭且未确立通用修复。本现场 WCH stub 读取也失败，使用 115200 ROM 路径完成只涉及 8 KiB 元数据的读取/校验；这不是 OTA 网络失败原因。 |

资料查阅日期：2026-12-30。设备接口以实际枚举 VID/PID 为准：Espressif 原生 USB 下载模式也会显示为 COM 号，不能把 Windows 端口号等同于独立 UART。板卡丝印及原资料见 [硬件资料](../hardware/README.md)。

**Evidence boundary:** These GitHub/web results are for debugging and discovery only. They are not paper-citation evidence and must not be added to the bibliography or used alone to support a research claim.
