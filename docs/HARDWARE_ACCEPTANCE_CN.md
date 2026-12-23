# 可重复实板验收

入口：[tools/run_hardware_acceptance.py](../tools/run_hardware_acceptance.py)。场景定义在[版本化清单](../tools/hardware_acceptance/cases.json)，本机参数参考[配置样例](../tools/hardware_acceptance/config.example.json)。这是验收工具，不改固件功能或组件版本。

默认只生成离线计划，不连接设备。当前设备下线，新增工具本轮仅做离线自检和本机HTTP/浏览器夹具验证；不能把工具的夹具结果当作新一轮实板通过。此前V1.2.22的实板结果仍见[原记录](LIVE_ACCEPTANCE_V1.2.22_CN.md)。

## 从哪里开始

Python 3.11或更高版本。计划和工具单元测试只需标准库；执行浏览器场景需Playwright及相应浏览器。使用独立环境，不改训练环境。例如Windows在项目根目录执行：

```text
py -3.11 -m venv private/hardware-env
private\hardware-env\Scripts\python -m pip install playwright
private\hardware-env\Scripts\python -m playwright install chromium
```

下文用`python`代表该独立环境中的解释器。查看清单或生成计划：

```text
python tools/run_hardware_acceptance.py --list
python tools/run_hardware_acceptance.py
```

输出为`reports/hardware-acceptance/时间-随机编号/report.json`，已加入Git忽略。已有目录不会覆盖。计划中所有场景是`SKIP`、执行数量为零；命令成功退出只表示计划已生成。

设备恢复在线并获得本次运行授权后，先从设备健康页核对设备ID、版本与完整构建。替换以下占位字符串，再选择所需场景；工具不扫描网络、不自动修改驱动或路由：

```text
python tools/run_hardware_acceptance.py --execute --device-url "http://DEVICE_IP" --expected-device-id "DEVICE_ID" --expected-version "1.2.22" --expected-commit "40_HEX_BUILD_SHA" --case F01 --case F03 --case F04-init
```

版本示例不锁定后续版本；运行时必须填写真实当前构建。身份不匹配、设备/SD/OTA忙碌或有待确认升级时，预检停止。默认无`--allow`，不执行写卡、节点修改、重启或OTA；所选场景缺少权限、配置或资源会明确跳过。

## 场景和授权

| 场景ID | 实际检查 | 额外条件 |
|---|---|---|
| F01 | 仅本浏览器app.js返回503，保持失败反馈且无级联异常，普通刷新恢复并保留会话标记；375/1440宽 | 浏览器故障注入，不改设备文件 |
| F03 | 4输入2输出合成GRU，128点恒值输出和独立RMSE/MAE；缺资源的停止/继续、实际运行次数和终态按钮 | 仅本次隔离浏览器导入与计算 |
| F04-init | 首次和刷新时延迟真实设备响应交付，检查操作锁，释放所有等待者，等待初始化结束 | 目录读取可能访问原配置服务器，不创建任务 |
| F04-query | 同一标签页恢复节点/授权，重复只读查询原已完成SOC任务 | 本机`cloud.soc_job`、独立预期`cloud.soc_rows`及推理授权 |
| F02-reconnect | 原SOH权重名称、禁执行边界、六宽与手机参数；真实设备网络离线重试/重连后完整快照相等 | 已完成SOH任务ID、预测点数、完整原名及推理授权 |
| F05 | SD空选禁用、单项选择、弹出后重开不挂载、显式重新识别 | `--allow sd-state`；当前目录有数据和模型 |
| SD-import | 指定资源分别导入，96点真实GRU及独立RMSE | `--allow sd-state`；`sd.data_id/model_id`及必要筛选，须是适用SOC/GRU资源 |
| SD-write | 合成128点结果保存两次，每个上传体分别与请求头/回执SHA、字节数和ZIP内容核对，文件名不重复 | 同时`--allow sd-state --allow sd-write` |
| F06 | 新建临时节点，同址空值保存保留授权，删除自己创建的节点并核对原节点恢复 | `--allow server-config`；原活动节点及一个空闲节点位 |
| ASSETS | 当前实际返回网页内容与可信正式包摘要匹配 | 本机`assets`或可信网页包及SHA |
| RESTART | 原页面跨正常重启，核对配置，三次普通刷新；不拦截HTTP缓存 | `--allow restart` |
| OTA | 指定可信目标，仅一次安装，启动确认、配置保留、同一个旧浏览器普通刷新和网页摘要 | `--allow ota`；目标版本/提交、可信目标网页摘要；设备信任就绪 |

`--case`与`--allow`均可重复，例如只做SD状态与写入：

```text
python tools/run_hardware_acceptance.py --execute --device-url "http://DEVICE_IP" --expected-device-id "DEVICE_ID" --expected-version "CURRENT_VERSION" --expected-commit "40_HEX_BUILD_SHA" --case F05 --case SD-write --allow sd-state --allow sd-write
```

显式挂载/弹出属于运行状态变化。工具保留初始弹出状态：初始已弹出则收尾重新弹出，初始正常则收尾保持可用；初始尚未挂载但未弹出的卡，明确允许状态测试后可保持挂载，不为了恢复懒挂载状态而重启设备。测试结果ZIP使用新名字保留在卡上，报告记录本次创建路径，不自动删除任何结果或原资源。

## 本机资源与云任务参数

把配置样例复制到根目录`hardware-acceptance.local.json`（已忽略），或放入`private/`，按需填写。**不得写入令牌/密码等凭据字段**；配置校验会拒绝此类字段。云任务必须是获准只读验证的已完成记录。

- `cloud.soc_job/soc_rows`：原任务ID及独立预期总行数。
- `cloud.soh_job/soh_points/soh_weight_name`：原SOH任务、实际预测点数和完整原始权重名称；不把完整展示点数误当预测点数。
- `sd.data_id/model_id`：明确选择的资源ID，避免随意取第一个模型用于不相干数据。`sd.filters`使用页面既有筛选ID与值；必要时可填`truth_column/truth_factor`，其余保留原资源映射。
- `assets`：相对网页路径到预期SHA256的映射；摘要应来自已验证正式产物，不能从待测设备读取后再把它自己当作基准。
- `ota.version/commit`：本次明确允许安装的目标；不同于命令行的当前版本/提交。

执行云端场景时使用`--config hardware-acceptance.local.json --token-stdin`：终端输入不回显，只驻留进程内存；自动化也可用进程环境变量`FLUXSCOPE_ACCEPTANCE_COMPUTE_TOKEN`。不将令牌作为命令行参数、文件或日志保存。每个新标签/上下文通过自己的授权入口初始化，不能假定sessionStorage跨标签共享。

工具在发送前拦截云任务的非只读操作，禁止`start/cancel/recover/upload`。本地构造模型用真实worker执行，但不向服务器新建推理任务。只有明确授权的设备操作端点可通过对应场景的网络守卫。

如需从正式`FluxScope-Hub-web.bin`提取工作台资源摘要，先独立验证正式产物，再加：

```text
--web-bundle "private/verified-release/FluxScope-Hub-web.bin" --web-bundle-sha256 "64_HEX_SHA_FROM_TRUSTED_MANIFEST"
```

提取沿用生产包解析校验，只选择无动态注入的工作台资源，排除压缩副本，避免把设备首页动态内容误当损坏。OTA必须使用目标网页包，而非当前旧包。

## OTA与异常恢复

OTA为独立可选场景，默认不执行。不覆盖bootloader/分区、不关闭设备签名及SHA验证、不自动降级、不重复安装已运行的目标。

安装按钮点击前，在用户目录`.fluxscope-hardware-acceptance/`独占创建该设备/目标的安装意图记录。请求超时或进程中断时记录仍保留；下次同目标不会自动重提。先检查设备真实运行状态与原报告，再由操作者明确处置记录；不能用删除记录、换`--state-dir`或反复重跑绕过未知状态核对。确认完成也保留记录追溯。

F06在首次修改前保存`pending_cleanup`：临时随机`.invalid`标记、原活动节点编号与原配置摘要。正常和异常退出均尝试只清理本次标记对应节点并恢复；无法确认恢复则失败并阻止后续操作。强制终止进程无法保证finally执行，须根据原报告人工核对；发现前次临时节点时不会继续创建或擅自删除。报告不保存原服务器地址和授权。

物理断电、刷坏镜像、密码/网段变更、格式化卡、删除原资源均不属于本工具默认或可选场景。它们需要独立计划与现场授权。

## 证据和结论

每次新建独立目录，包含总报告、各场景脱敏网络事件与页面状态；OTA另存阶段采样。网络日志去掉查询参数、请求体与授权头，仅保留路径、状态和必要缓存/类型信息；默认最多500条并标记达到上限，不把截断日志说成完整轨迹。默认不截图，显式`--screenshots`可能保存原资源名等私有内容，只留本机授权位置。

执行中或被中断而未完成的场景保持`RUNNING`，未知状态记为未完成，均不汇总为通过。正常结束才汇总`PASS/FAIL/SKIP`；失败原记录与后续新运行分别保留，不用覆盖原目录的方式消除失败。

旧浏览器跨重启/OTA场景不注册网络拦截器，因为Playwright路由会影响HTTP缓存。它们以固定设备入口操作并观察原页面；其他场景的只读/操作守卫不构成缓存性能或真实缓存证明。状态等待使用明确轮询，记录页面可见性和导航计时；不能把RAF等待停顿直接认定为设备故障，也不因此宣称原偶发超时已修复。

| 退出码 | 结论 |
|---|---|
| 0 | 所选场景通过；或离线计划生成成功（由`mode`区分） |
| 1 | 场景失败或收尾未通过 |
| 2 | 参数/身份/预检阻断，未继续验收 |
| 3 | 所选场景有跳过，属于部分完成 |

未选场景不在通过范围内。需求若含多个子场景，例如F04-init与F04-query，只选择其中一个时需求覆盖仍标`PARTIAL`；不能用单个子项通过宣称整类问题验收完成。设备不在线、权限未开、云端配置缺失分别记录实际原因，不无限重试、不改断言凑通过。

## 长期运行与维护

```text
python -m unittest discover -s tests -p test_hardware_acceptance.py -v
python tests/hardware_acceptance_browser.py
```

[离线CI](../.github/workflows/hardware-acceptance-tools.yml)在Windows/Linux跑测试器契约，三浏览器跑本机HTTP、内存SD/节点/OTA状态夹具和真实网页/worker。模拟OTA不验证实体Flash、真实签名或电源故障；云端SOH完整任务仍须在授权后端/实板环境执行F02-reconnect。普通CI不使用现场地址、生产凭据或用户数据。

工具自检发现并登记了[Firefox早到脚本错误反馈问题#30](https://github.com/jimjury/FluxScope-Hub/issues/30)。严格F01仍返回`FAIL`；自检只对已独立确认的精确“503＋loading阶段错误＋提示元素不存在＋S未定义且无额外异常”指纹验证工具正确报告失败，保留产品`FAIL`及问题链接后继续独立测试。其他失败不被豁免；CI工具自检成功不等于产品F01通过。这里没有修改固件或宣称修复了OTA刷新超时。

新增或修改功能时，在现有清单补充稳定场景ID、需求映射、操作权限、独立预期与清理条件；同时补工具自检/夹具，并核对已有失败场景。场景函数、清单、文档和现有回归关联更新，避免另造一份清单。未来上线设备后先只读预检，再按本次授权选择场景；每轮报告绑定实际设备构建，不复用旧绿色结果。
