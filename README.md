# ESP32 Wake-on-LAN

MicroPython 固件，从 DTU 平台定时获取 MQTT 和待唤醒主机配置。

## DTU 参数

| 参数 | 说明 | 示例 |
|---|---|---|
| `host` | MQTT 服务器 | `broker.example.com` |
| `port` | MQTT 端口 | `1883` |
| `username` | MQTT 用户名 | `device01` |
| `passwd` | MQTT 密码 | `secret` |
| `maclist` | MAC 地址 JSON 数组 | `["AA:BB:CC:DD:EE:01", "AA:BB:CC:DD:EE:02"]` |

`maclist` 也支持对象数组，例如 `[{"name":"电脑", "mac":"AA:BB:CC:DD:EE:01"}]`。

## MQTT 主题

- `{imei}/time`：连接后立即发布一次，之后每 1 秒发布 `YYYY-MM-DD HH:MM:SS`。
- `{imei}/wakeup`：接收 `1` 到 `n`，对应 `maclist` 第 1 到第 n 项。
- `{imei}/result`：魔术包发出成功发布 `1`，参数或发送失败发布 `0`。

## 部署

修改 `config.py` 中的 WiFi、IMEI 和设备密钥，把本目录中的所有 `.py` 文件上传到 ESP32-S3 文件系统根目录，然后复位设备。目标主机需在 BIOS/网卡设置中启用 Wake-on-LAN，并与 ESP32 位于允许 UDP 广播的同一局域网。
## DTU平台

https://dtu.msgbox.cn

## MQTTPANEL可视化面板

https://panel.msgbox.cn