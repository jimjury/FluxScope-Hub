# 校园网页认证（ESP32 V1.2.12）

网络管理的 Wi-Fi 区显示已连接名称。扫描结果将同名同安全类型的接入点合并；信号强弱独立显示，悬停可查看 dBm。dBm 是接收功率单位，负值越接近0通常越强，并非SSID后缀；固件不会擅自删掉真实SSID中的-dm或其他字符。开放校园网密码留空，企业认证网络不能用普通密码配置。

## 电脑与手机共用步骤

1. 连接校园的2.4GHz Wi-Fi。通过USB或设备热点打开网络管理，点击“检测 ESP32 联网”。
2. 需要网页认证时，点击“开启临时认证通道”。电脑也可先通过USB操作，再用电脑Wi-Fi连接设备的 FluxScope-后六位 热点；热点密码 FluxScope-Setup。
3. 已在设备热点上也要断开重连，更新DHCP/DNS配置。手机暂时关闭移动数据、VPN和私人DNS，选择继续使用无互联网的设备热点；电脑暂时断开其他互联网接口，避免学校实际授权另一台设备。电脑与手机必须都让认证流量经过ESP32；只在校园Wi-Fi上登录不能证明ESP32被授权。
4. 在完整浏览器打开网络管理中的学校认证网页链接，或新标签打开 http://neverssl.com/ 触发学校跳转。核对学校站点后在学校原页登录，不输入设备密码，不忽略证书警告。原网络管理页保留，设备不会抓取、存储或自动提交校园账号密码。
5. 回到 http://192.168.4.1/network.html 点击“检测 ESP32 联网”。成功后关闭通道；最长10分钟，断线、改变上游或重启自动关闭。普通资源代理与浏览器推理仍可独立工作。联网检测未知时不等同失败，可能是学校屏蔽检测域名或设备时钟未同步。

## 适用边界

本功能让临时热点用户流量经ESP32的STA地址发出，供正常校园网页授权使用，不绕过校园政策。学校可能禁止共享、限制终端类型、依赖专用客户端或使用802.1X/eduroam；这些方案不能通用保证，必要时向网管登记页面显示的无线MAC/IP，或使用个人手机2.4GHz热点。手机浏览器、电脑浏览器和学校认证站之间的兼容仍须在现场验证。

短时通道仅应在自己操作期间开启，持有设备热点密码的其他终端在通道有效时也可能联网；完成后立即关闭。USB DHCP不广播新的默认网关或DNS，不自动更改Windows路由/驱动。未启用端口映射。

## 软件验证方法

浏览器按Playwright设备配置设置viewport、userAgent、deviceScaleFactor、isMobile、hasTouch，覆盖Chromium/Android和WebKit/iPhone，再用Firefox检查标准兼容。比较截图与实际DOM几何、触控至少44px、输入16px、横屏、窄屏和200%缩放；模拟不能代表实体手机系统网络行为。参考：[Playwright Emulation](https://playwright.dev/docs/emulation)、[ESP-IDF软AP+STA示例](https://github.com/espressif/esp-idf/tree/v5.5.3/examples/wifi/softap_sta)、[NAPT接口](https://docs.espressif.com/projects/esp-idf/en/latest/esp32/api-reference/network/esp_netif_programming.html)。

如果上游校园网与设备热点或USB网段重叠，临时通道会拒绝开启并显示原因。USB冲突可从设备健康中心修改USB网段；与固定热点192.168.4.0/24冲突时请换用其他上游或请网管协助，不自动改变热点地址导致用户失联。
