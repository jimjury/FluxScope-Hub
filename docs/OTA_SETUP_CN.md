# V1.2.2 签名 OTA 与验收

部署、更新及故障处理以[当前维护手册](OPERATIONS_CN.md)为准；本页保留专题使用说明。


本文件说明签名无线 OTA 的可选配置。EXE 自动更新和完整 USB 镜像发布不依赖 OTA 生产密钥；实际硬件由用户验收。

## 正式发布配置
OTA 同时更新 ESP32 固件与工作台网页。生产密钥由仓库所有者在可信电脑生成和保管，不提交私钥，不使用测试密钥作为信任根。

- 在本地生成 ECDSA P-256 私钥、公钥并妥善保管。可使用 OpenSSL：`openssl ecparam -name prime256v1 -genkey -noout -out ota-private.pem`；`openssl pkey -in ota-private.pem -pubout -out ota-public.pem`。
- 仓库 Settings / Secrets and variables / Actions：私钥 PEM 放入 Secret `FLUXSCOPE_OTA_SIGNING_KEY_PEM`，公钥 PEM 放入 Variable `FLUXSCOPE_OTA_PUBLIC_KEY_PEM`。
- 正式构建将公钥编入 ESP32；发布工作流签名并校验实际资产。两个配置均为空时仅发布桌面 EXE 与完整 USB 镜像及其完整性清单；不公开无线 OTA 资产。仅配置一项或签名验证失败时禁止发布。
- 本地完整烧录之前将可信公钥写入 firmware/main/ota_trust.pem。占位内容不允许通过签名验证。
- 现有 V1.2.0 设备首先用对应完整 USB 烧录镜像升级 bootloader，不能使用 OTA app 镜像替代完整烧录包。保留原 EXE 进行救援。
- 在同时具备有效生产签名与对应设备信任公钥的后续版本，OTA：连接 Wi-Fi，打开设备健康中心，检测正式版本，确认更新，等待网页与应用写入备用槽。启动后检查版本、网页、USB 和网络，确认成功后才验收。

## 验收矩阵
| 类别 | 必测 | 当前 |
|---|---|---|
| OTA | 签名正确/错误、哈希错误、版本、设备型号、容量、断网、断电、回滚 | 待测 |
| 设备入口 | Win10/11 RNDIS/NCM、备用地址、重新插拔、网段冲突 | 待测 |
| 设备健康 | 真实内存/Flash/USB/Wi-Fi 状态，诊断导出无凭据 | 待测 |
| 节点 | 两节点资源隔离、切换、在线探测、自动选新任务、原任务绑定 | 待测 |
| 推理 | 浏览器关闭、USB 拔出、断网、进程崩溃、主机重启、重复任务、队列、输入变更拒绝恢复 | 待测 |
| 回放 | 全量/抽样、暂停继续速度结束、删除本地记录、切回本地推理 | 待回归 |
| 发布 | 三 EXE、两个 USB 镜像、OTA 资产、版本/提交/哈希、旧更新器 | 待构建 |
| 真实 ESP32 | 设备 USB/Wi-Fi、内存峰值、断电和连续多轮 OTA | 未实测 |

不得用软件模拟代替真实 ESP32 结论。
