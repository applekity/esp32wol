"""Wake-on-LAN 魔术包发送。"""

import socket
import time


def normalize_mac(value):
    """将常见 MAC 写法转换成 12 位大写十六进制字符串。"""
    text = str(value or "").strip()
    for char in (":", "-", ".", " "):
        text = text.replace(char, "")
    text = text.upper()
    if len(text) != 12:
        raise ValueError("MAC 地址长度不正确")
    try:
        int(text, 16)
    except ValueError:
        raise ValueError("MAC 地址包含非十六进制字符")
    return text


def _magic_packet(mac):
    mac_bytes = bytes(int(mac[index:index + 2], 16) for index in range(0, 12, 2))
    return b"\xff" * 6 + mac_bytes * 16


def send(mac, port=9, repeat=3, delay_ms=100):
    """向全网广播 WOL 包；无异常即表示数据包发送成功。"""
    normalized = normalize_mac(mac)
    packet = _magic_packet(normalized)
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        except (AttributeError, OSError):
            pass
        for index in range(max(1, int(repeat))):
            sock.sendto(packet, ("255.255.255.255", int(port)))
            if index + 1 < repeat:
                try:
                    time.sleep_ms(delay_ms)
                except AttributeError:
                    time.sleep(delay_ms / 1000.0)
    finally:
        sock.close()
    return normalized
