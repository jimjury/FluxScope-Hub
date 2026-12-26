# 系统状态与诊断设计记录

调研日期：2026-12-26；实现前审查管理器、更新器、双 HTTP 服务、镜像校验、发布工作流及现行文档。

- [OpenTelemetry 日志数据模型](https://opentelemetry.io/docs/specs/otel/logs/data-model/)：采用组件身份、版本、时间、关联 ID；当前使用轻量标准库事件，不引入遥测服务器或自动上传。
- [OWASP Logging Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet/)：采用允许字段导出，排除凭据、正文、地址和个人路径；不依赖对原始日志做单次正则脱敏。
- [Windows 版本资源](https://learn.microsoft.com/en-us/windows/win32/menurc/version-information)、[VerQueryValueW](https://learn.microsoft.com/en-us/windows/win32/api/winver/nf-winver-verqueryvaluew)：只读取 EXE 元信息，不执行未知旧程序探测版本；运行身份来自启动登记，校验 PID 创建时间以排除复用。
- [PyInstaller 版本文件](https://www.pyinstaller.org/en/stable/usage.html)：版本与构建提交来自相同构建输入，实际打包后回调校验。

本机无代理回环探测与现有 Funnel 配置复用；公网身份必须与本机进程实例一致。可观察性不能只依赖 TCP 端口、修改时间或磁盘提交标记。未知状态明确显示，禁止静默转绿。状态检查在工作线程执行，UI 只消费结果；旧项目的迟到结果不得覆盖新选择项目。

不新增远程管理、任意命令执行、远端采集代理或自动服务重启。不修改 ESP32 固件与科研计算逻辑。白名单诊断包不包括私有资产；旧服务与异机工具需升级/分别导出，不能伪造全链路可观测能力。

构建与发布拆为只读复用的 desktop-validation 工作流和仅 main 可写的发布工作流。依据 [GitHub 复用工作流权限规则](https://docs.github.com/en/actions/reference/workflows-and-actions/reusing-workflow-configurations)，嵌套调用不能提升令牌权限；候选验证不复用带发布权限的整个工作流。
