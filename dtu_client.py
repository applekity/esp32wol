"""DTU 平台 HTTPS 参数轮询。"""

import sys

MICROPYTHON = sys.implementation.name == "micropython"
try:
    import ujson as json
except ImportError:
    import json
try:
    import usocket as socket
except ImportError:
    import socket
try:
    import ussl as ssl
except ImportError:
    import ssl


def _parse_base(base):
    base = (base or "").strip().rstrip("/")
    if base.startswith("https://"):
        tls, rest = True, base[8:]
    elif base.startswith("http://"):
        tls, rest = False, base[7:]
    else:
        tls, rest = False, base
    if ":" in rest:
        host, port = rest.split(":", 1)
        return host, int(port), tls
    return rest, (443 if tls else 80), tls


def _wrap_tls(sock, host):
    if MICROPYTHON:
        try:
            return ssl.wrap_socket(sock, server_hostname=host, cert_reqs=ssl.CERT_NONE)
        except (TypeError, AttributeError):
            return ssl.wrap_socket(sock, server_hostname=host)
    return ssl.create_default_context().wrap_socket(sock, server_hostname=host)


def _send_all(sock, data):
    sent = 0
    while sent < len(data):
        sent += sock.send(data[sent:])


def _post_json(host, port, path, payload, tls, timeout=10):
    address = socket.getaddrinfo(host, port)[0][-1]
    sock = socket.socket()
    sock.settimeout(timeout)
    try:
        sock.connect(address)
        if tls:
            sock = _wrap_tls(sock, host)
        body = json.dumps(payload).encode()
        headers = (
            "POST %s HTTP/1.1\r\nHost: %s\r\nContent-Type: application/json\r\n"
            "Content-Length: %d\r\nConnection: close\r\n\r\n" % (path, host, len(body))
        )
        _send_all(sock, headers.encode() + body)
        chunks = []
        while True:
            chunk = sock.recv(512)
            if not chunk:
                break
            chunks.append(chunk)
        raw = b"".join(chunks)
    finally:
        sock.close()

    header, _, body = raw.partition(b"\r\n\r\n")
    try:
        status = int(header.split(b" ")[1])
    except (IndexError, ValueError):
        status = 0
    try:
        result = json.loads(body.decode("utf-8"))
    except ValueError:
        raise OSError("DTU 返回内容无法解析")
    if status != 200 or result.get("code") != 0:
        raise OSError(result.get("message") or ("HTTP %d" % status))
    return result.get("data") or {}


def poll(base, imei, secret, firmware_version, param_version):
    host, port, tls = _parse_base(base)
    return _post_json(host, port, "/api/dtu/poll", {
        "imei": imei,
        "secret": secret,
        "firmware_version": firmware_version,
        "param_version": param_version,
    }, tls)
