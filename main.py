"""ESP32-S3 DTU Wake-on-LAN 固件。

DTU 参数：host、port、username、passwd、maclist(JSON 数组)
MQTT：
  <imei>/time    每分钟发布本地时间 YYYY-MM-DD HH:MM:SS
  <imei>/wakeup  接收 1~n，选择 maclist 中对应主机发送 WOL
  <imei>/result  发布 1（魔术包发送成功）或 0（失败）
"""

import time
from machine import freq

try:
    import ujson as json
except ImportError:
    import json

import config
import dtu_client
import mqtt_client
import wifi
import wol

PARAMS_FILE = "/params.json"


def _log(message):
    print("[WOL]", message)


def _pick(params, *keys):
    for key in keys:
        value = params.get(key)
        if value not in (None, ""):
            return value
    return ""


def _parse_maclist(value):
    if isinstance(value, str):
        value = json.loads(value or "[]")
    if not isinstance(value, list):
        raise ValueError("maclist 必须是 JSON 数组")
    result = []
    for item in value:
        raw = item.get("mac") if isinstance(item, dict) else item
        result.append(wol.normalize_mac(raw))
    return result


def _settings_from_params(params):
    host = str(_pick(params, "host", "mqtthost", "mqtt_host") or "").strip()
    try:
        port = int(_pick(params, "port", "mqttport", "mqtt_port") or 1883)
    except (TypeError, ValueError):
        port = 1883
    tls_text = str(_pick(params, "tls", "mqtttls", "mqtt_tls") or "").lower()
    return {
        "host": host,
        "port": port,
        "username": str(_pick(params, "username", "mqtt_user", "user") or ""),
        "password": str(_pick(params, "passwd", "password", "mqtt_password", "pass") or ""),
        "tls": tls_text in ("1", "true", "on", "yes"),
        "maclist": _parse_maclist(_pick(params, "maclist", "mac_list") or []),
    }


def _load_params():
    try:
        with open(PARAMS_FILE) as file:
            data = json.loads(file.read())
        settings = data.get("settings")
        if not isinstance(settings, dict) or not settings.get("host"):
            return None, 0
        settings["port"] = int(settings.get("port") or 1883)
        settings["maclist"] = _parse_maclist(settings.get("maclist") or [])
        return settings, int(data.get("version") or 0)
    except (OSError, ValueError, TypeError):
        return None, 0


def _save_params(settings, version):
    try:
        with open(PARAMS_FILE, "w") as file:
            file.write(json.dumps({"version": version, "settings": settings}))
        return True
    except OSError as exc:
        _log("参数保存失败: %s" % exc)
        return False


def _apply_dtu_data(data, current, current_version):
    try:
        version = int(data.get("param_version") or current_version)
    except (TypeError, ValueError):
        version = current_version
    params = data.get("params") or {}
    if not params:
        return current, version, False
    try:
        fresh = _settings_from_params(params)
    except (ValueError, TypeError) as exc:
        _log("DTU 参数无效: %s" % exc)
        return current, current_version, False
    if not fresh["host"]:
        _log("DTU 参数缺少 MQTT host")
        return current, current_version, False
    changed = fresh != current
    if _save_params(fresh, version):
        _log("DTU 参数已保存，主机数量: %d" % len(fresh["maclist"]))
        return fresh, version, changed
    return current, current_version, False


def _topics():
    base = config.IMEI
    return {
        "time": base + "/time",
        "wakeup": base + "/wakeup",
        "result": base + "/result",
    }


def _connect_mqtt(settings, topics):
    client = mqtt_client.MQTTClient(
        settings["host"], settings["port"],
        client_id="esp32wol-" + config.IMEI,
        username=settings["username"], password=settings["password"],
        use_tls=settings.get("tls", False),
    )
    client.connect()
    client.subscribe(topics["wakeup"])
    _log("MQTT 已连接: %s:%d" % (settings["host"], settings["port"]))
    return client


def _sync_time():
    try:
        import ntptime
        ntptime.host = config.NTP_HOST
        ntptime.settime()
        _log("网络时间同步成功")
        return True
    except Exception as exc:
        _log("网络时间同步失败: %s" % exc)
        return False


def _local_time_text():
    local_seconds = time.time() + config.TIMEZONE_OFFSET_HOURS * 3600
    value = time.gmtime(local_seconds)
    return "%04d-%02d-%02d %02d:%02d:%02d" % value[:6]


def _handle_wakeup(client, payload, settings, topics):
    success = False
    client.publish(topics["result"], "1" if success else "0")
    try:
        text = payload.decode().strip().strip('"')
        number = int(text)
        if number < 1 or number > len(settings["maclist"]):
            raise ValueError("编号超出范围 1~%d" % len(settings["maclist"]))
        mac = wol.send(
            settings["maclist"][number - 1], config.WOL_PORT,
            config.WOL_REPEAT, config.WOL_REPEAT_DELAY_MS,
        )
        success = True
        _log("已发送唤醒命令: #%d %s" % (number, mac))
    except Exception as exc:
        _log("唤醒失败: %s" % exc)
    client.publish(topics["result"], "1" if success else "0")


def main():
    if config.CPU_FREQ_MHZ:
        try:
            freq(config.CPU_FREQ_MHZ * 1000000)
        except (ValueError, OSError):
            pass

    settings, param_version = _load_params()
    client = None
    topics = _topics()
    next_poll = 0
    next_connect = 0
    next_time_publish = 0
    next_ntp_sync = 0

    while True:
        try:
            if not wifi.is_connected():
                _log("正在连接 WiFi...")
                wifi.connect(config.WIFI_SSID, config.WIFI_PASSWORD, config.WIFI_POWER_SAVE)
                next_ntp_sync = 0

            now = time.time()
            if now >= next_ntp_sync:
                time_synced = _sync_time()
                now = time.time()
                next_ntp_sync = now + (config.NTP_RESYNC_INTERVAL if time_synced else 60)

            if now >= next_poll:
                try:
                    data = dtu_client.poll(
                        config.DTU_BASE, config.IMEI, config.DEVICE_SECRET,
                        config.FIRMWARE_VERSION, param_version,
                    )
                    settings, param_version, changed = _apply_dtu_data(
                        data, settings, param_version,
                    )
                    if changed and client:
                        client.close()
                        client = None
                        next_connect = 0
                    next_poll = now + config.DTU_POLL_INTERVAL
                except Exception as exc:
                    _log("DTU 参数获取失败: %s" % exc)
                    next_poll = now + config.DTU_RETRY_INTERVAL

            if settings and client is None and now >= next_connect:
                try:
                    client = _connect_mqtt(settings, topics)
                    next_time_publish = 0
                except Exception as exc:
                    _log("MQTT 连接失败: %s" % exc)
                    client = None
                    next_connect = now + config.MQTT_RECONNECT_INTERVAL

            if client:
                for _ in range(10):
                    message = client.check_msg()
                    if not message:
                        break
                    if message[0] == topics["wakeup"]:
                        _handle_wakeup(client, message[1], settings, topics)

                now = time.time()
                if now >= next_time_publish:
                    client.publish(topics["time"], _local_time_text())
                    next_time_publish = now + config.TIME_PUBLISH_INTERVAL
                client.keepalive()

            time.sleep(0.2)
        except Exception as exc:
            _log("运行异常: %s" % exc)
            if client:
                client.close()
                client = None
            next_connect = time.time() + config.MQTT_RECONNECT_INTERVAL
            time.sleep(2)


if __name__ == "__main__":
    main()
