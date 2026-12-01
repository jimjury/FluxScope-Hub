# 指标与性能口径

p=模型标量×输出显示倍率；y=真实值×真实值显示倍率。在row>=warmup上：

- RMSE=sqrt(mean((p-y)^2))；MAE=mean(abs(p-y))。
- SOC显示百分数时，界面单位统一写%，其含义为两个SOC百分数的绝对差，数值与原百分点口径相同，不是相对百分比误差，也不是MAPE。
- 初始化点仍执行并保留输出，不评分；无标签/无评分点的指标为null，不以0代替。

## 计时

perf_counter包围predict_one，包括张量转换、设备传输、模型执行/状态更新、读取标量。CUDA前后同步。自定义其他GPU框架需适配器自己同步。

排除数据解析、归一化、模型加载、评分、内存采样、磁盘、绘图、暂停和等待。第一点和初始化点纳入计时；记录total/mean/min/max/P50/P95/P99、第一点和计算吞吐。

CNN/TCN/Transformer前缀重算成本随历史增长；不把平均值当固定成本，也不当作BMS实机测量。

- replay_wall_seconds：加载完成到回放结束，含等待、暂停、评分和写盘。
- total_wall_seconds：worker进入run到结束，含ML库导入/解析/模型加载，不含服务创建快照和启动子进程前开销。
- data_seconds：数据读取、转换、检查。
- model_load_seconds：适配器创建、权重加载与CUDA同步。

浏览器运行中墙钟为客户端估计，最终以worker summary为准。

## 内存

worker RSS包含解释器、模型和载入的整段数据，不含控制服务/浏览器。psutil优先，Windows用系统API回退。每16点和最后一点采样；峰值可能漏掉短时尖峰，不是严格硬件峰值。

CUDA另记max_memory_allocated（MiB），不等于驱动总显存。自定义非PyTorchGPU框架的显存需另行适配。

## 精度

模型特征float32、真实值和指标float64。原始输出不裁剪、不平滑；单步与1024点分块可有浮点微差，不承诺逐位相同。SOC数码仪表限制0–100%且最多两位小数，超界原值在其旁提示；曲线、CSV/JSON和误差计算均保留真实原值，不按仪表显示值重新评分。
