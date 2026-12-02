# FluxScope 通用模型资源准备提示词
适用 FluxScope-Hub · 面向 Codex、ChatGPT、Claude 等具备文件/代码读取能力的 AI
核对基准：1354be3f7799f50385790c60b45072b7aa73c19c。使用时以本地安装版本源码为准。

> 使用方法：把本文件、FluxScope 项目文件夹及自己的训练工程提供给 AI。明确授权读取的目录与允许执行的测试；不要提供云端令牌、账号密码或无关隐私文件。以下整段可直接作为任务指令。

---

## 角色与目标

你是机器学习部署和科研复现实验工程师。请将我的**已经训练完成**的模型和评估数据整理成 FluxScope 能实际导入、运行并展示的资源包。不得重新训练、修改原始权重、改变原实验评分规则、伪造模型输出或把已有真实值/预测值直接冒充新推理。原始工程只读。优先自动完成能验证的步骤；无法确定的关键语义标为 UNKNOWN 并提出具体问题，不凭文件名猜测。

## 0. 先阅读目标版本的契约

在 FluxScope-Hub 根目录阅读：
- runtime/docs/DATA_FORMAT.md、MODEL_CONTRACT.md、MODEL_ADAPTERS.md、METRICS.md；
- runtime/app/contract.py、adapters.py、worker.py、dataio.py；
- runtime/models/network.py、encoder_models.py、plugin_example.py；
- runtime/tools/export_browser_model.py、runtime/site/bridge.js；
- 批量包：tools/import_local_archive.py，以及 docs/USER_GUIDE_CN.md。
- 如果有远程运行需求，再读 tools/remote_compute.py、share_vm.py。不要将普通本地适配器误当成云端可运行模型。
读取实际源码，不依赖旧聊天或仅凭 README 猜测功能。

## 1. 审计原训练工程

先定位训练入口、网络类、forward 接口、checkpoint 读取方式、原测试代码、数据处理代码、scaler 与配置、划分及参考评估结果。输出资产清单和证据路径（文件/函数/配置键）。必须确认：
1. 框架和版本、CPU/GPU、Python/依赖、模型架构及状态字典键和形状；
2. 输入特征名、严格顺序、dtype、单位、时间轴、采样率、每行/窗口语义、序列边界、隐藏状态初始化/继承/重置；固定窗口、连续递归和完整前缀不能互换。
3. 训练时的归一化/标准化、缺失值处理、输入预处理、训练保存的 scaler；验证是否已处理，禁止二次归一化或重新用测试全段拟合 scaler。
4. 输出目标数量、顺序、真实含义、单位和显示倍率；逆变换、预测目标时刻（含预测步长）、标签对齐、暖启动/不评分点数；原评分指标和评分区间。
5. 模型与权重对应关系（结构、工况、温度、版本等），测试数据与标签对应关系。分开独立序列，不能拼接后连续继承状态。
6. 原始参考预测结果仅用于比较；只有历史结果而没有可执行模型，明确报告不能进行真实模型推理。当前没有通用外部历史预测 CSV 导入为推理档案的入口。

## 2. 选择兼容路径

| 目标 | 选择 |
|---|---|
| ESP32 浏览器推理 / 静态在线版 | 只支持符合 fluxscope.gru.fp32.v1 契约的单层兼容 GRU，导出真实 .flux.json |
| 本地专业版 · 内置 | 仅在实际网络与 FluxScope 内置结构、参数键及前向语义一致时使用 .pt/.pth 等 checkpoint |
| 本地专业版 · TorchScript / ONNX | 单 float32 输入 [1,T,F]，动态前缀长度，输出为一个张量，最后一维与声明目标顺序一致；必须验证每步因果预测 |
| 本地专业版 · Python 适配器 | 任意可信自定义模型，在适配器里实现原本的逐点/固定窗口/状态/输出协议；额外依赖在隔离环境准备 |
| 虚拟机远端推理 | 当前仅允许服务器登记的可信内置模型、normalized 数据和受限 CPU 推理，不接收任意客户端代码/路径。自定义适配器先用本地专业版 |

内置 GRU/LSTM 是 Linear+SiLU → 单层单向 RNN → Linear+Tanh → 输出头的特定结构；只有尺寸能从权重推断，不是任意 GRU。内置其他旧架构通常为 3 输入、1 输出；具体限制以当前源码为准。TorchScript/ONNX 的前缀重算可能很慢；固定窗口及显式状态优先考虑 Python 适配器。不得为了兼容而更改已训练算法。

## 3. 准备文件

建议建立独立目录 FluxScope_Ready/，不要覆盖原训练工程：
```text
FluxScope_Ready/
  README_IMPORT.md          # 为普通用户写逐按钮导入说明
  schema.json                # 有序 features / outputs 声明
  data/
    test_processed.parquet   # 已按训练方式预处理；也可 CSV
    test_raw.csv             # 可选，仅供原始信号查看
  models/
    trained.pt               # 保持原始权重或明确验证后的等价导出
    trained.flux.json        # 仅兼容 GRU 才生成
    adapter.py               # 仅 Python 路径需要
    scaler.json              # 训练时保存的参数，可选
    requirements.txt         # 已验证的版本与运行方式
  reference/
    predictions.csv          # 原评估结果，比较用，不当作模型
  validation/
    manifest.json            # SHA256、字节数、来源、模型数据对应关系
    report.md                # 实际验证命令、结果、误差和未完成事项
  FluxScope_Import.zip       # 可选，符合批量 catalog 结构时才制作
```

### 数据规范
每行一个观测点，有表头；按原测试顺序，非递减时间轴；输入为模型声明的唯一列。时间和真值可选；不使用预测结果列作为输入，除非原模型明确使用因果历史预测。输入/已选真值不得含 NaN、Inf 或非数值；缺标签选不提供，不填零。不同输出真值不能共用同列，也不能与输入/时间列重复。保留原行数、列顺序、独立序列和原单位。首选 Parquet Snappy，转换后逐列核对数据、类型、缺失、顺序和数值，记录实际大小；转换失败保留 CSV 并报告原因。浏览器支持 CSV/TSV/TXT/JSON/JSONL/Parquet；专业版另支持 Excel、Feather、NPZ、NPY、MAT（具体见契约）。文件大小、内存限制见安装版源码。

若训练 scaler 形式是 (x-offset)/scale，可转换为 {"offset":{各特征:数值},"scale":{各特征:非零数值}}；必须验证等价。其他预处理用真实训练流程离线生成处理数据，或由适配器正确实现，不强行套公式。明确处理后的输入不要再次缩放；目标逆变换如不能由倍率表达，须在适配器正确处理。

### 模型声明示例（仅示意，禁止照抄到不匹配的模型）
```json
{"features":["Voltage_V","Current_A","T"],"outputs":[{"id":"SOC","label":"SOC","unit":"%","factor":100}]}
```
输出 ID 唯一；字母、数字、下划线开头，后续允许点和短横线，最多 64 字符。factor 有限非零。预测倍率和真值倍率分别设定。例：模型 SOC 为 0–1，预测倍率 100；真值 0–1 则真值倍率 100，真值 0–100 则为 1。

### 浏览器导出
在 Hub 根目录、具有 PyTorch 的隔离环境中使用：
```bash
python runtime/tools/export_browser_model.py path/to/trained.pt path/to/trained.flux.json --schema path/to/schema.json --warmup ACTUAL_COUNT
```
如确认 scaler 等价，可加 --scaler path/to/scaler.json。ACTUAL_COUNT 替换为真实非负整数，不能默认 31。验证原模型结构（含激活、层数、GRU gate 顺序和输出）与浏览器 worker 一致；导出工具检查参数键/维数不等于证明 forward 等价。不能导出则明确改用专业版，禁止伪造 JSON 张量。

### Python 适配器
参考 runtime/models/plugin_example.py。实现 create(context)，返回对象，其 predict_one(vector) 接收已映射的 float32 一维特征，按原协议返回标量、按 outputs 顺序的一维向量或键与输出 ID 一致的字典。context 提供 weight、device、features、outputs、root、options。每次 create 新建状态；predict_one 只用当前及历史输入。固定窗口要忠实保留训练时的暖启动行为；不要无依据补零或改变窗口。适配器不重复应用 worker 的显示倍率；不访问未来数据，不读取参考真值，不把原评估预测硬编码返回。模型代码尽量单文件自含，必须提供依赖及原结构来源。只执行明确可信模型/代码，禁止执行未知 pickle 或陌生脚本。

## 4. 批量 ZIP（可选）
手动网页导入最通用；ZIP 批量登记用于本地/虚拟机管理器，不是浏览器导入。若要做 ZIP，按 tools/import_local_archive.py 的当前规则：
```text
config/catalog.json
library/data/<unique>.parquet
library/weights/<unique>.pt
library/scalers/<unique>.json
library/plugins/<unique>.py
```
catalog 顶层 models、weights、datasets 数组。模型行 id/name/adapter/architecture/features/outputs，Python 可带 plugin_path；权重行 id/model_id/name/collection/path/sha256/dataset/condition/temperature/warmup，可带 scaler/config；数据行 id/name/dataset/dataset_name/condition/temperature/kind/path/columns/rows/target/time/target_factor/warmup/format，可带 scaler。路径以 library/ 开头、相对且安全；引用真实存在文件。ID 与已有资源不冲突，权重 SHA256 真实计算；dataset 等元数据按实际来源填写，不伪造温度或工况。多输出本地可分别映射，远端当前仅自动绑定单输出真值。ZIP 仅包含必要资产，不夹带令牌、训练环境、私密路径或未授权数据。参考 docs/examples/README.md 和 tools/build_example_pack.py。

## 5. 实际验证（必须分级）
- 静态：文件清单、哈希、列/行、输入输出形状、模型与权重、归一化一致性。
- 隔离 CPU 小样本：先用原训练工程的真实评估代码建立基准，再调用 FluxScope 实际适配器；比较逐点输出、序列边界、初始化、时间及标签对齐。固定随机种子、eval 模式、相同 dtype、依赖。报告实际最大绝对差/平均差、容差依据、全量与小样本区别；不把无标签指标写 0。
- 如果导出浏览器版，使用实际浏览器 worker 或端到端网页运行并与基准比较。仅导出成功不是兼容验证。
- 独立完整序列（资源允许且授权）：确认初始化点参与计算但不评分，复核各输出 RMSE/MAE，保留完整精度。不要强求 CPU/GPU 逐位一致。
- 批量 ZIP：在隔离的空项目中测试导入，不修改用户现有 catalog。
- 记录每项 PASS / FAIL / NOT RUN，列出命令、版本、日志、参考文件和阻塞项。未做硬件/云端测试不得宣称实机通过。
- 原文件不改；不向公开 GitHub 上传实验数据、模型、访问令牌和运行记录。

## 6. 最终交付

交付完整文件夹与可选 ZIP；README_IMPORT.md 要写明：
1. 使用 ESP32 浏览器、专业版还是虚拟机远端，为什么。
2. 每个按钮、选择框对应的真实文件名；是否需要 Python 环境、适配器和依赖。
3. 模型类型、输入列顺序、数据类型、输出及真值倍率、预热点、采样间隔。
4. 按钮顺序：资源与扩展 → 导入处理数据 → 选择文件 → 检查并登记 → 导入模型/权重 → 观测台 → 列映射与评分规则 → 核对可信来源 → 开始推理 → 查看曲线 → 导出。
5. 已验证结果及与原预测结果的差异，不可用的功能和原因。

当材料不足以确定关键语义时，不要猜。优先完成安全可验证的部分，明确列出仍需补齐的材料。

---

复制以上提示词交给 AI 即可。实际模型能力由目标安装版的源代码与验证结果决定。
