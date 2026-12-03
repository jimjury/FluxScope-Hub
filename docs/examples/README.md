# 最小手动导入示例
这是公开演示模型及 64 行合成测试序列。**不是真实实验，也不是经过重新训练的模型。** trend 为示意真值，仅用于演示绘图和评分功能，不代表准确率。
下载 [test_processed.csv](test_processed.csv) 和 [model.flux.json](model.flux.json)（GitHub 文件页右上 Download raw file）。[schema.json](schema.json) 仅供参考，不上传权重框。

1. 浏览器版或本地专业版 → 资源与扩展 → 导入处理数据 → 选择 test_processed.csv → 检查并登记。
2. 导入模型与权重 → 选择 model.flux.json → 登记模型与权重。
3. 返回观测台，选择新登记的模型、权重和数据，列映射为 特征 A → 特征 A、特征 B → 特征 B，真值列 trend（倍率 1），时间 time，预热点 0。信任自己确认过的公开示例模型。
4. 开始推理。示例输出 factor=1；完成后应有 64 点、两种输入信号和一个目标轨迹。实际指标以运行结果为准。
5. 专业版如需要一次导入的 ZIP，在 Hub 根目录运行 `python tools/build_example_pack.py`，然后使用管理器导入生成的 ZIP。浏览器不支持这个批量包。脚本仅生成示例，不修改现有 catalog。
真实训练工程请用 [AI 通用提示词](../AI_ASSET_PREPARATION_PROMPT.md) 准备，不能把示例权重用于其他真实任务。
