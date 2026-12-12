# ESP32-S3 HW-678A（N16R8）硬件资料

本项目使用用户确认的 HW-678 系列双 Type-C 开发板，目标型号 HW-678A（ESP32-S3-WROOM-1，16 MB Flash、8 MB PSRAM）。HW-678B（8 MB Flash、2 MB PSRAM）不是当前固件目标。资料来源：用户 2026-12-04 提供的 HW-678 产品参数、功能引脚及焊桥说明原图。板厂资料不是实机电气验证结果。

## 原图归档

原图文件名：`ESP32-S3-N16R8-Pinout.jpg`（1026 × 2048，408196 字节）。

SHA256：`745af3bed5adf3fa3910354c9135790de2ed2a36823eb3a54ec31cdd83448320`。

原始 JPG 尚待上传至本目录；此处记录其身份及内容，不代表图像已入库。

## 硬件要点

| 项目 | 原图说明及项目用途 |
|---|---|
| 主控 | ESP32-S3-WROOM-1 模组 |
| HW-678A | 16 MB Flash、8 MB PSRAM |
| HW-678B | 8 MB Flash、2 MB PSRAM；不可直接使用当前 16 MB 分区镜像 |
| 接口 | 双 Type-C，COM 用于常规串口烧录/日志；USB 用于原生 USB/OTG，FluxScope 使用 RNDIS 或 NCM |
| 板载 RGB | 原图将 RGB 标为 IO48，正文与图内灯珠型号文字不完全一致（WS2818 / WS2812），实际器件型号需核实 |
| BOOT / RST | 原图 BOOT 对应 GPIO0；RST 用于复位 |
| IN-OUT 焊桥 | 原图称短接或 0 欧电阻连接后 5Vin 可输出 5 V |
| RGB 焊桥 | 原图称短接或 0 欧电阻连接，RGB 默认连接 |
| USB-OTG 焊桥 | 原图称短接或 0 欧电阻连接，USB 丝印 Type-C 口可使用 OTG |

## 开发及接线约束

- 区分板级供电与 GPIO 逻辑电平；不得把原图的“工作电压 3.3~5V”解释为 GPIO 可直接承受 5 V。
- 外接电路或修改焊桥前断电，并核对实际板版本、模组及厂商电路图，避免电源反灌、引脚冲突或损坏。
- 原图属于功能引脚示意，并非完整电路原理图。原生 USB 引脚、Flash/PSRAM 占用引脚、启动配置引脚须结合芯片/模组官方资料及实板核对，不根据图片标签直接更改固件引脚映射。
- 本次仅归档资料，不修改固件、驱动、分区、版本或已发布 EXE。

## 外接 Micro SD 模块

[用户提供的 5V SPI 模块原图、身份和接线](sd-module/README.md)。默认 SCK=GPIO12、MOSI=GPIO11、MISO=GPIO13、CS=GPIO10；使用 2GB Micro SD 卡。实板供电、模块丝印及 IO 电平仍需接线前核对。
