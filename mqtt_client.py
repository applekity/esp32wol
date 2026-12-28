"""极简 MQTT 3.1.1 QoS0 客户端。"""

import sys

MICROPYTHON = sys.implementation.name == "micropython"
try:
    import usocket as socket
except ImportError:
    import socket
try:
    import ustruct as struct
except ImportError:
    import struct
try:
    import utime as time
except ImportError:
    import time

TIMEOUT_ERRNOS = (11, 110, 116)


class MQTTTimeout(OSError):
    pass


def _is_timeout(exc):
    if exc.args and exc.args[0] in TIMEOUT_ERRNOS:
        return True
    text = str(exc).lower()
    return "timed out" in text or "timeout" in text or "eagain" in text


def _encode_length(value):
    result = b""
    while True:
        digit = value % 128
        value //= 128
        if value:
            digit |= 0x80
        result += bytes([digit])
        if not value:
            return result


def _string(value):
    data = value.encode() if isinstance(value, str) else value
    return struct.pack(">H", len(data)) + data


class MQTTClient:
    def __init__(self, host, port=1883, client_id="esp32", username="", password="",
                 keepalive=60, use_tls=False, ping_timeout=15):
        self.host = host
        self.port = port
        self.client_id = client_id
        self.username = username
        self.password = password
        self.keepalive_seconds = keepalive
        self.use_tls = use_tls
        self.ping_timeout = ping_timeout
        self.sock = None
        self.packet_id = 0
        self.last_ping = 0
        self.ping_at = 0

    def _send(self, data):
        sent = 0
        while sent < len(data):
            sent += self.sock.send(data[sent:])

    def _recv_exact(self, size, timeout):
        self.sock.settimeout(timeout)
        result = b""
        while len(result) < size:
            try:
                part = self.sock.recv(size - len(result))
            except OSError as exc:
                if _is_timeout(exc):
                    raise MQTTTimeout()
                raise
            if not part:
                raise OSError("MQTT 连接已断开")
            result += part
        return result

    def _read_packet(self, timeout=1):
        header = self._recv_exact(1, timeout)[0]
        length = 0
        multiplier = 1
        while True:
            try:
                byte = self._recv_exact(1, 2)[0]
            except MQTTTimeout:
                raise OSError("MQTT 数据包接收不完整")
            length += (byte & 0x7f) * multiplier
            if not byte & 0x80:
                break
            multiplier *= 128
        try:
            body = self._recv_exact(length, 2) if length else b""
        except MQTTTimeout:
            raise OSError("MQTT 数据包接收不完整")
        return header, body

    def connect(self, timeout=10):
        self.close()
        address = socket.getaddrinfo(self.host, self.port)[0][-1]
        sock = socket.socket()
        sock.settimeout(timeout)
        sock.connect(address)
        if self.use_tls:
            import ssl
            if MICROPYTHON:
                sock = ssl.wrap_socket(sock, server_hostname=self.host)
            else:
                sock = ssl.create_default_context().wrap_socket(sock, server_hostname=self.host)
        self.sock = sock
        flags = 0x02
        payload = _string(self.client_id)
        if self.username:
            flags |= 0x80
            payload += _string(self.username)
        if self.password:
            flags |= 0x40
            payload += _string(self.password)
        body = _string("MQTT") + bytes([4, flags]) + struct.pack(">H", self.keepalive_seconds) + payload
        self._send(bytes([0x10]) + _encode_length(len(body)) + body)
        header, response = self._read_packet(timeout)
        if header != 0x20 or len(response) < 2 or response[1] != 0:
            self.close()
            raise OSError("MQTT 连接被拒绝: %r" % (response,))
        self.last_ping = time.time()
        self.ping_at = 0

    def close(self):
        if not self.sock:
            return
        try:
            self._send(b"\xe0\x00")
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass
        self.sock = None

    def subscribe(self, topic, qos=0):
        self.packet_id = self.packet_id % 65535 + 1
        body = struct.pack(">H", self.packet_id) + _string(topic) + bytes([qos])
        self._send(bytes([0x82]) + _encode_length(len(body)) + body)

    def publish(self, topic, payload, retain=False):
        data = payload.encode() if isinstance(payload, str) else payload
        body = _string(topic) + data
        self._send(bytes([0x31 if retain else 0x30]) + _encode_length(len(body)) + body)

    def check_msg(self):
        if not self.sock:
            return None
        try:
            header, body = self._read_packet(0.05)
        except MQTTTimeout:
            return None
        self.ping_at = 0
        if header & 0xf0 != 0x30 or len(body) < 2:
            return None
        topic_length = (body[0] << 8) | body[1]
        if len(body) < 2 + topic_length:
            return None
        topic = body[2:2 + topic_length].decode()
        return topic, body[2 + topic_length:]

    def keepalive(self):
        if not self.sock:
            return
        now = time.time()
        if self.ping_at and now - self.ping_at > self.ping_timeout:
            raise OSError("MQTT 心跳超时")
        if now - self.last_ping >= self.keepalive_seconds // 2:
            self._send(b"\xc0\x00")
            self.last_ping = now
            self.ping_at = now
