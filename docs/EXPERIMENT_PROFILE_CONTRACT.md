# 通用实验任务契约（实施中）

默认任务 SOC；明确切换后才进入 SOH。任务使用同一观测台 DOM、样式、图标、Canvas 工具、输入信号和手机视图，不叠加外层页面。

## 资源与数据

模型可声明 `task_profile`，例如 `{id:"soh",axis_origin:0,warmup_control:false,metrics:["RMSE","MAE","MAPE"],state:"independent_rows"}`。未声明的既有模型属于默认 SOC 工作区，原行为不变。

一个迁移任务对应一套权重和一个数据资源，不创建 19 个模型或 6270 个用户任务。数据文件采用普通 JSON 包装：

```json
{
  "format":"fluxscope.experiment.v1",
  "task_profile":{"id":"soh","group_column":"segment","key_column":"Cycle","display_column":"display_index"},
  "features":["Avg_Capacity","Max_Capacity","v_low","v_high"],
  "data":[{"segment":"1","Cycle":24,"display_index":7,"Avg_Capacity":0.55,"Max_Capacity":0.64,"v_low":3.6,"v_high":3.655,"SOH":0.9}],
  "display_groups":[{"id":"1","label":"片段 1","rows":[{"key":17,"features":[0.56,0.65,3.6,3.655],"truth":0.91}]}],
  "reference":[],
  "provenance":{}
}
```

示例仅说明字段关系，不是可用于推理的完整实验数据。已有 load_table/readRows 读取 `data`，因此原始推理输入仍是保存的测试点。`display_groups` 提供完整展示域；参考预测与新结果分开。完整展示索引来自完整组内位置，不能把测试子集重排成连续完整点。

目录模型、权重、数据沿用既有 catalog 及受保护的云资源协议。数据资源自身既包含原推理行又包含完整展示上下文，避免跨来源隐藏额外路径或失去文件哈希绑定。权重 dataset 指向对应的数据资源 ID。

## 执行与展示

已登记的 `SOHUDA` 为可信内置行独立 CNN，原 checkpoint/scaler 保留。新增 `fluxscope.sohuda.fp32.v1` 浏览器格式包含原始 float32 参数和保存的分段归一化，不训练、不拟合、不硬编码参考输出。既有 GRU 走原计算分支。

专业版、云端与浏览器以明确的 group_selection 限制实际推理行。只有资源登记的分组列可用于选择；远程接口不得接受客户端解释器、路径或代码。执行结果保留组、原样本键和完整展示位置，并沿用现有持久任务、暂停、停止、恢复和授权。

前端按结果的 group/display_index 合并到完整真实曲线，未预测位置保留 null；连接实际预测点只是绘图，不生成中间预测数据。单组评分仅该组，多组按各组指标等权平均。RMSE/MAE 的显示 % 沿用原 SOH 比例误差×100，不等同于 MAPE。

数据/模型/权重在本地、云端、SD 使用相同声明。SD 不执行模型，模型由电脑/手机浏览器 worker 执行；新增内核必须随固件站点打包，权重/实验数据仅存在外置 SD 或用户明确选择的存储中。

## 验证分层

原引擎同环境输出、生产适配器、JSON 等价导出、真实浏览器 worker、原历史参考分别核验。历史阈值未通过不得冒充通过或改阈值。实际执行范围、完整展示范围和导出必须独立检查。研究原工程保持只读，私有资产不进入公开 GitHub。
