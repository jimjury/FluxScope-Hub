# 管理器与烧录工具原生布局及操作状态

日期：2026-12-26。基准 main cf529092186a096d878a2beee6dc165632b6ba0b。
用户先认可网页布局与交互预览，再授权实施、GitHub 发布、本地替换及启动服务。范围为 Manager 1.2.7→1.2.8、Flasher 1.2.4→1.2.5；仅工具内固件设置，ESP32 页面、固件、PC 与科研计算不变。

## 依据与方案

复用同日已核查且仍适用的官方研究：[Microsoft 命令栏](https://learn.microsoft.com/en-us/windows/apps/design/controls/command-bar)、[按钮](https://learn.microsoft.com/en-us/windows/apps/design/controls/buttons)、[响应式布局](https://learn.microsoft.com/en-us/windows/apps/design/layout/responsive-design)、[确认对话框](https://learn.microsoft.com/windows/apps/design/controls/dialogs-and-flyouts/dialogs)、[esptool v4 读写命令](https://docs.espressif.com/projects/esptool/en/release-v4/esp32s3/esptool/basic-commands.html)。
采纳按对象分组、就近命令、自然宽度、真实禁用与危险操作确认；采用现有 Tk/ttk 与后端，不引入网页壳或新 UI 框架，不因设计增加擦除/强制中止写入能力。原生标题栏沿用系统；窄窗口整组换列并可滚动，不缩字或把常用命令再藏入菜单。

## 需求与影响矩阵

| ID | 要求/入口 | 实施及回归 | 边界 |
|---|---|---|---|
| N01 | 原服务、Funnel、令牌、导入/缓存/模型/镜像/源码/EXE/日志入口不减少 | manager_view 显式任务卡片，原 manager 后端；既有 desktop 测试及原生按钮链 | 不公开私有令牌，不改权限范围 |
| N02 | 启动/停止/忙碌/确认/取消与窗口生命周期 | control_state 统一策略；manager 同步锁定输入，结束后重新核验；真实 Tk 回调测试 | 停止含本项目 Funnel；关窗仅关 UI |
| N03 | 组件刷新与设备版本 | system_status 只读探测，显式 origin 校验、错误隔离、epoch 抑制过期结果；设备详情 | 另一台电脑 ESP32 不可达时明确未连接，镜像不代表设备已升级 |
| N04 | 全部烧录参数、手动 BIN、RNDIS/NCM、引擎与提醒、网络设置保留 | flasher_view 原生分组，原回调；字段/备份/失败恢复测试 | 真串口/Flash/USB 网卡由用户实板验收 |
| N05 | 备份失败停止、跳过需确认、独立 EXE/Flash 备份 | 写入前复查文件/地址/容量/正式镜像声明；未知结果显式重新识别 | 识别成功不宣称固件完整或网页在线 |
| N06 | 旧更新入口、配套源码与独立版本 | 仅 manager/flasher 版本递增；source-stable 增加 desktop 触发并要求三个 EXE 与未变固件校验门禁 | 不重发 PC / 固件，不改发布安全规则 |
| N07 | 保存、导出、不同尺寸和终端 | 原配置、诊断导出与事务更新复用；原生尺寸/字体缩放及实际 EXE 检查 | 手机页面/科研资源对应关系未修改，仅关联回归 |

原功能清单来自旧源码控件声明与回调（63 个声明含重复和弹窗，并非63项通过数量）；首次部署仍可在未有项目/Python时下载源码，独立 CPU 环境及旧 checkpoint 授权默认拒绝保持。字段、令牌、资产、路径及日志存储沿用；设备地址新增独立配置，保存前合并当前设置。

## 根因与验证闭环

旧界面顺序堆叠按钮、常用操作藏于下拉；任务结束把所有按钮恢复为 normal，状态与真实后端脱离。改为布局构建与状态策略分离，按钮和执行回调均核对准入；只读刷新不能隐式启动服务/Funnel。
旧状态检查与动作结果异步交错，旧目录结果可能覆盖新选择；按目录和操作 epoch 核对，公网检查结果在对应动作完成后接受，轮询只读本地映射并保留明确时间的上次公网结果。
首次原生行为测试发现 busy 到下次 tick 之间目录仍可编辑，已改同步锁定并保留断言。测试清理还发现 Tk9 原生进度 timer 脚本返回 tuple，不能通过 Python after_cancel 作为 Python命令删除；测试用 Tcl 取消调度、由各控件销毁自身命令，不放宽业务预期。

测试入口：desktop/tests/test_control_state.py、test_native_flows.py、test_native_layout.py、既有 service_lifecycle / setup / updater / download / backup 测试；tests/test_system_status.py、tests/test_source_release.py、tests/ui_copy_contract.py；CI 再测试实际打包 EXE 的在线更新/下载、维护导出、重复导出及设备提醒入口。实时服务和正式下载验收以检查点及交付记录为准，不以源码测试冒充最终产物。

## 经验去重

沿用 EXP-004/005/006/011 与 AGENTS 第1/2/3/4/5/7节，仅在第2节原操作生命周期条款补足“事实推导准入、同步锁定、完成后重核”及“镜像/文件/运行态分开核验”。没有新增同义总规则或将本次像素数升级为通用约束；具体布局和测试留本记录。
