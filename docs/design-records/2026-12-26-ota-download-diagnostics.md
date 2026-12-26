# OTA 下载失败证据保留

日期：2026-12-26。基线：6f96056bf4526e010a08e3537645133be63a7ab7。

## 依据与决策

- [ESP-IDF v5.5.3 HTTP客户端接口](https://github.com/espressif/esp-idf/blob/v5.5.3/components/esp_http_client/include/esp_http_client.h)：使用当前正式构建SDK的`esp_http_client_get_errno`及`esp_http_client_get_and_clear_last_tls_error`，在客户端清理前采集；每次开始先清除旧TLS错误，避免后续成功携带前一次的错误。
- [ESP-TLS错误定义](https://github.com/espressif/esp-idf/blob/v5.5.3/components/esp-tls/esp_tls_errors.h)：仅明确DNS/超时/握手证据时分类，未知保留代码。HTTP302可能是此前响应，并不能单独说明最后TLS失败原因。
- 复用既有健康中心、状态API与导出；不增加远程管理权限、第三方网络探测或持久Flash写入。16条固定结构历史、任务临界区快照、PSRAM临时副本，序列化与网络发送不持有临界区。
- 常规状态轮询只返回计数；完整记录由既有USB状态API的显式`trace=1`或既有诊断导出读取。任务忙碌时不创建大型cJSON历史快照，保留RAM记录并返回busy状态，避免诊断放大TLS内存压力。展开/关闭/重新展开按请求身份处理，旧取消回调不能覆盖新读取；失败后允许恢复相同内容。
- 跳转Location只即时转换为镜像/GitHub/GitHub索引/GitHub下载节点/其他类别；不缓存或导出原始地址、签名查询参数、头和凭据。导出对嵌套记录使用字段/枚举白名单。

## 关联影响

| 范围 | 变更/回归 |
| --- | --- |
| 两种USB固件 | 同一OTA实现；SDK编译、会话/回退/无部分重放、签名/哈希/分区/回滚契约 |
| 健康中心 | 折叠记录、六宽度、已有失败与恢复按钮、脱敏导出；不增加装饰小字 |
| 服务镜像与GitHub | 请求及安全策略不变，不自动同步/修改生产服务；回归下载包完整性 |
| 数据/模型/科研计算/SD | 不修改契约与资产；既有全量回归 |
| EXE/移动登录/设备管理 | 不改版本或发布二进制；兼容与关联流程回归 |

原失败可由注入SDK结果重现，但不能把模拟DNS/TLS故障说成现场根因。新诊断须先安装到设备；旧版本在此之前的底层错误不可追溯还原。RAM历史重启即失效，应先导出再重启。
