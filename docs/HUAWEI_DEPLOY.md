# FluxScope Huawei · 双 EXE 候选版

独立分支 huawei-cloud，以 1354be3f7799f50385790c60b45072b7aa73c19c 的 Hub 5 为基线，保留 VM main 与原 latest 发布。不是复制 VM 部署：服务器改为 Linux systemd + SSH/SFTP，专属 TLS 证书，无 Funnel、Docker、域名和 Torch。云端默认只读，不支持远程模型执行；使用端电脑继续进行预测，保留八种资源组合、缓存、轨迹显示和本地记录。

## 首次使用
1. 等待 Huawei independent release 的真实 CI 成功。打开仓库 Releases 中 huawei-stable/manifest.json，选择 manifest 的 huawei-<run>-<attempt> 发布，下载 FluxScope-Huawei-Manager.exe 和 FluxScope-ESP32-Flasher.exe（务必放在独立目录，别替换 VM EXE）。同一发布还提供 RNDIS/NCM BIN 与完整源码 ZIP。候选产物不等于硬件验收。
2. 在已经通过华为云控制台登录的 CloudShell 执行：for f in /etc/ssh/ssh_host_*_key.pub; do ssh-keygen -lf "$f" -E sha256; done 。只复制其中 SHA256:... 指纹到管理器（空格分隔），而非从未经验证网络首次连接自动信任。输入公网 IPv4、SSH 22、root 密码或私钥。密码不保存；如 root SSH 未开放须本人用控制台配置合规授权。不要在聊天/GitHub 分享密码、私钥、令牌。
3. 点击测试 SSH，再部署/更新服务器。程序下载同一 commit 的源码 ZIP，检查 SHA256，经 SFTP 传至 root 私有暂存区，只安装白名单程序。独立 /opt/fluxscope-huawei/releases/<commit>、/var/lib/fluxscope-huawei 与 fluxscope-huawei.service，固定端口 8766。不会停止或修改 22、443、5678 及其他未知服务。若以前已在 8766 运行其他程序，拒绝安装；先自行确认旧服务。默认仅绑定回环。
4. 点击导入实验 ZIP，选择 SOC_View.zip。服务通过原目录登记与哈希校验导入，不执行模型、不会把实验资产上传 GitHub。导入后重新生成资源索引。可选准备 Parquet 缓存：独立 Linux venv 安装 pandas/pyarrow/psutil，逐数据集精确回读验证，限内存 512MiB。若 venv 模块缺失，按 Ubuntu 提示安装 python3-venv；若网络/内存不足保留原 CSV，不改变原数据。准备操作期间仅停 FluxScope。
5. 确认中国大陆服务器的备案/接入要求，允许华为云安全组 TCP 8766；不要开放 8879、5678 或修改既有安全组规则。点击开启公网，再获取连接配置并测试公网 TLS。公网入口只允许已授权目录和文件；/health 不含实验资产，远程作业关闭。私有 CA 仅绑定所选配置，不全局安装、不关闭证书或主机名验证。
6. 从同一 Huawei Release 的烧录器选择 RNDIS（Windows 10 优先）或 NCM；更新前备份设备，用户确认烧录，USB 设备地址 192.168.10.1。Wi-Fi 配网后在管理器点击配置 USB 设备，或在设备网页导入私有 JSON 并保存。测试目录。固件存储 CA/令牌/URL，不存储实验资源。通过公网 IP 的 TLS 证书兼容性仍需要真板测试。
7. 在管理器本地页选择独立目录与已有 Python/Conda，下载本地源码、导入本地 ZIP、启动本地推理。可选 USB 转发（电脑可离线）或经显式私有 CA 的电脑 HTTPS 直连（电脑需联网），原专业版访问 http://127.0.0.1:8879/。本地运行环境仍需已有依赖。换传输方式前停止本地服务。私有 CA 不直接要求浏览器信任全系统证书，故设备页隐藏浏览器直连链接；使用专业版直连或 USB。
8. 更新中心检测 Huawei 发布；同版本同步按钮更新独立 PC 与服务器源码，不替换原始实验文件。服务器更新后自动验收本机带令牌的 TLS 目录；失败回退到原程序，保留数据/令牌/CA。管理器自身及烧录器沿用 EXE 自更新。关窗口后服务器 systemd 和本地后台进程继续运行。首次开机、烧录、账号授权、修改安全组均需本人操作。

## 边界
- 服务器证书为专属根 CA + IP SAN 叶证书，定时检查叶证书并提前续期；根 CA 不自动替换。IP 变更须显式迁移，避免静默更换信任。私有连接 JSON 不提交，不在日志显示读取令牌。
- 下载文件与完整目录沿用 Hub 5 API；专业版逐文件 SHA256 与缓存校验；不使用云端 GPU / Python 执行接口。未来确有需要另开受限远程推理。
- 公开仓库仅源码、合成测试和候选产物，不包含真实 IP、用户密码、实验数据、证书私钥或连接文件。SHA256 同一发布完整性校验不是独立代码签名。
- 这套分支初始实现尚未登录用户实际服务器，也未在 Windows 或 ESP32 硬件现场测试。以 CI 和后续现场验证为准。独立更新通道不会改动现有 VM latest。
