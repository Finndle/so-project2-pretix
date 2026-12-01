#!/usr/bin/env python3
"""Capture a real pretix control-panel order list via Edge CDP."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import struct
import time
import urllib.request
from pathlib import Path

HOST = "127.0.0.1"
PORT = 9222
OUT = Path("report/evidence/pretix-orders.png")


class WS:
    def __init__(self, url: str):
        assert url.startswith("ws://")
        rest = url[5:]
        hostport, path = rest.split("/", 1)
        host, port = hostport.split(":")
        self.sock = socket.create_connection((host, int(port)), timeout=20)
        key = base64.b64encode(os.urandom(16)).decode()
        req = (
            f"GET /{path} HTTP/1.1\r\nHost: {hostport}\r\n"
            "Upgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(req.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            buf += self.sock.recv(4096)
        self.id = 0

    def send(self, text: str):
        data = text.encode()
        header = bytearray([0x81])
        n = len(data)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack("!H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack("!Q", n)
        mask = os.urandom(4)
        header += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        self.sock.sendall(bytes(header) + masked)

    def recv(self) -> str:
        h = self._read(2)
        opcode = h[0] & 0x0F
        n = h[1] & 0x7F
        if n == 126:
            n = struct.unpack("!H", self._read(2))[0]
        elif n == 127:
            n = struct.unpack("!Q", self._read(8))[0]
        mask = self._read(4) if (h[1] & 0x80) else None
        payload = self._read(n)
        if mask:
            payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        if opcode == 0x9:  # ping
            self._pong(payload)
            return self.recv()
        if opcode == 0x8:
            raise RuntimeError("websocket closed")
        return payload.decode(errors="replace")

    def _read(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise RuntimeError("socket closed")
            buf += chunk
        return buf

    def _pong(self, payload: bytes):
        mask = os.urandom(4)
        data = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes([0x8A, 0x80 | len(data)]) + mask + data)

    def cmd(self, method: str, params: dict | None = None) -> dict:
        self.id += 1
        mid = self.id
        self.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg.get("result", {})


def main() -> None:
    import sys

    if len(sys.argv) < 2:
        raise SystemExit("usage: capture_pretix_orders.py <session-cookie-value>")
    session_cookie = sys.argv[1]
    target_url = sys.argv[2] if len(sys.argv) > 2 else "http://localhost:18000/control/event/solab/hot-event/orders/"
    out_path = Path(sys.argv[3]) if len(sys.argv) > 3 else OUT

    targets = json.load(urllib.request.urlopen(f"http://{HOST}:{PORT}/json"))
    page = next(t for t in targets if t.get("type") == "page")
    ws = WS(page["webSocketDebuggerUrl"])
    ws.cmd("Page.enable")
    ws.cmd("Runtime.enable")
    ws.cmd("Network.enable")
    ws.cmd("Emulation.setDeviceMetricsOverride", {"width": 1400, "height": 1000, "deviceScaleFactor": 1, "mobile": False})
    ws.cmd("Network.setCookie", {
        "name": "pretix_session",
        "value": session_cookie,
        "url": "http://localhost:18000",
        "path": "/",
    })

    ws.cmd("Page.navigate", {"url": target_url})
    time.sleep(4)
    text = ws.cmd("Runtime.evaluate", {"expression": "document.body.innerText.slice(0,1200)", "returnByValue": True})
    print(text)
    shot = ws.cmd("Page.captureScreenshot", {"format": "png", "fromSurface": True})
    data = base64.b64decode(shot["data"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(data)
    print(out_path, len(data), hashlib.sha256(data).hexdigest()[:16])


if __name__ == "__main__":
    main()
