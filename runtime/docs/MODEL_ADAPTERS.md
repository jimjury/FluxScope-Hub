# 模型与权重

## 内置

GRU/LSTM 采用投影、单层单向循环、Tanh 瓶颈和两层输出头。输入、投影、hidden、瓶颈和输出头尺寸从权重读取；输入和输出宽度必须与模型声明匹配。不是任意自定义 GRU 都兼容。

支持含model/state_dict/model_state_dict的checkpoint或裸state_dict，严格校验键和维数。六编码器定义见models/encoder_models.py，恢复Transformer位置倍率。BiLSTM为原项目PrefixEndpointBiLSTM，不是离线全序列双向预测。

递归网络保留状态；CNN/TCN/Transformer对截至当前的完整前缀重算端点，长序列更慢。

## 导出模型

TorchScript / ONNX 通用模式接收一个 float32 张量 `[1, prefix_length, features]`，需支持动态前缀长度。命名多目标模式要求一个 Tensor，最后一维为输出目标数，取最后时间片。多个张量、显式状态、自定义输入协议请通过 Python 适配器转换。旧登记保留单输出兼容路径。

## Python

上传单个.py文件及权重，提供create(context)，返回有predict_one(vector)的对象。

context 包含 weight（绝对路径）、device、features（声明顺序）、outputs（有序输出定义）、root 和 options。vector 是按列映射和固定 scaler 转换后的 float32 一维特征。predict_one 只使用当前点和此前状态，返回标量、有序数值向量，或以声明的输出 ID 为键的字典；可选 close 清理资源。

完整模板models/plugin_example.py。其他库如joblib/sklearn可在适配器中加载，所选环境需安装依赖。单独一个.pkl/.joblib不能自动知道结构与输入输出协议。

worker负责显示倍率、评分、计时和存储；适配器不要重复乘显示倍率，不要读取未来输入。建议单文件自含，额外依赖需在分享环境安装。

PyTorch完整checkpoint、pickle/joblib和Python可执行代码，只运行可信来源；首次执行用户模型在界面确认。数据不上传云端，服务仅监听127.0.0.1。

完整的模型声明、列映射及导出格式见 [通用模型与数据契约](MODEL_CONTRACT.md)。
