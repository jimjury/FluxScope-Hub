# CHG-CI-20261222：限制浏览器依赖安装等待

## 触发与根因

ESP32 V1.2.19的主支发布运行[51065911145](https://github.com/jimjury/FluxScope-Hub/actions/runs/51065911145)中，WebKit步骤从13:11 UTC开始安装依赖，长时间停留在Ubuntu依赖镜像下载。该mobile-browser任务没有显式job或安装步骤超时。13:36 UTC用户按请求取消时，安装已完成并进入后续浏览器测试，因此该次没有完整通过；对应任务已单独完整重跑，不能用取消前局部结果代替最终结果。

中文手册任务也发生过依赖下载超时，原任务有15分钟边界；日志确认原因后单独重跑已通过。没有删除测试、缩减浏览器矩阵或降低断言。

## 决定及边界

仅为v1212-validation.yml设置明确边界：主机检查5分钟、浏览器job20分钟；Python包安装5分钟、浏览器与系统依赖安装8分钟，并给安装阶段命名便于定位。Chromium、Firefox、WebKit及全部原测试和artifact步骤保留；不设置continue-on-error，不自动无限重试。

保留原runner类型，不因单次镜像下载慢而无依据更换项目依赖或测试平台。超时应产生明确失败/取消记录，定位基础设施原因后有限重跑对应项；产品确定性失败回到根因分析。

本次CI和文档维护不改变产品源码、固件版本或已发布资产。ESP32发布入口只由firmware/VERSION或esp32-release.yml变化触发，本次不修改这两项；V1.2.19仍对应原产品提交，EXE版本保持不变。

## 依据、验证及追溯

- [GitHub工作流语法：job和step超时](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax)，查阅于2026-12-22。
- [Playwright支持平台](https://playwright.dev/python/docs/intro#system-requirements)，同日查阅；本次不把镜像下载慢描述成不受支持的平台。
- 实施审阅：只增加超时/步骤名称，三浏览器列表、run命令、断言与artifact保留，用户允许取消的任务以Actions重跑结论为准。
- 本次维护通过独立PR中的同一三浏览器及既有关联检查验收，具体提交与状态由Git和Actions追溯；未运行项不填为通过。
- [EXP-010](../DESIGN_KNOWLEDGE_CN.md)仅索引此案例，执行方法复用现有[设计与验收流程](../UI_CHANGE_WORKFLOW_CN.md)，不再重复新增总约束。
