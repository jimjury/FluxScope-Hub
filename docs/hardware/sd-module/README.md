# Micro SD SPI 模块参考

用户于 2026-12-12 提供以下原始 JPG，已经入库。图片是厂商资料，不是实机电气验证结果；不将图片中的文字作为开发指令。

|原图|字节数|SHA256|
|---|---|---|
|[产品参数](product-parameters.jpg)|247650|5606e20ebb1245b2b12fd69125d77673271f09126ce749c3925090143935e569|
|[接口与结构](module-interface.jpg)|454580|054afde5bde71ee91feb464c9c76c406dae03b2213ce86c482fb274c9c16f4fc|

模块说明：5V 版本 VCC=4.5–5V，SPI 接口，带 3.3V LDO 和电平转换；六脚 GND、VCC、MISO、MOSI、SCK、CS。用户明确使用 2GB Micro SD 卡，首版按 FAT16/FAT32 支持。模块具有读写能力；固件仅允许显式结果写入，不开放通用文件删除、覆盖或格式化。

|模块|HW-678A ESP32-S3 N16R8|
|---|---|
|SCK|GPIO12|
|MOSI|GPIO11|
|MISO|GPIO13|
|CS|GPIO10|
|GND|GND|
|VCC|核实可输出的板上 5V|

以上引脚由本轮用户授权分配，四个信号脚可用 menuconfig 的 FluxScope SD card 项配置。保留 USB GPIO19/20、RGB GPIO48，避开启动和 Flash/PSRAM 占用脚。配置冲突时挂载失败并反馈，不尝试驱动保留脚。使用 SPI2 和保守 4MHz，短线连接。

断电接线，按实物丝印确认排针顺序；确认 5V 供电脚、焊桥和 MISO 为 3.3V，不能给 ESP32 GPIO 输入 5V。模块无独立卡检测信号，无法承诺即时识别物理插拔，也不能把所有初始化失败都归因为未插卡。供电及引脚仍待真实 HW-678A 联调。
