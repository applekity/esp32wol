"""WiFi STA 连接。"""

import time
import network

STAT_WRONG_PASSWORD = getattr(network, "STAT_WRONG_PASSWORD", 2)
STAT_NO_AP_FOUND = getattr(network, "STAT_NO_AP_FOUND", 3)
PM_POWERSAVE = getattr(network.WLAN, "PM_POWERSAVE", None)
PM_PERFORMANCE = getattr(network.WLAN, "PM_PERFORMANCE", None)


def _apply_power_save(wlan, power_save):
    mode = PM_POWERSAVE if power_save else PM_PERFORMANCE
    if mode is None:
        return
    try:
        wlan.config(pm=mode)
    except (OSError, ValueError):
        pass


def connect(ssid, password, power_save=True, timeout=20):
    if not ssid:
        raise OSError("config.py 中未填写 WiFi 名称")
    wlan = network.WLAN(network.STA_IF)
    if not wlan.active():
        wlan.active(True)
    if wlan.isconnected():
        _apply_power_save(wlan, power_save)
        return wlan
    try:
        wlan.disconnect()
    except OSError:
        pass
    try:
        wlan.connect(ssid, password)
    except OSError:
        wlan.active(False)
        time.sleep(0.5)
        wlan.active(True)
        wlan.connect(ssid, password)
    deadline = time.time() + timeout
    while not wlan.isconnected():
        status = wlan.status()
        if status == STAT_WRONG_PASSWORD:
            raise OSError("WiFi 密码错误")
        if status == STAT_NO_AP_FOUND:
            raise OSError("未找到 WiFi: %s" % ssid)
        if time.time() > deadline:
            raise OSError("WiFi 连接超时，状态码 %d" % status)
        time.sleep(0.5)
    print("WiFi 已连接:", wlan.ifconfig()[0])
    _apply_power_save(wlan, power_save)
    return wlan


def is_connected():
    return network.WLAN(network.STA_IF).isconnected()
