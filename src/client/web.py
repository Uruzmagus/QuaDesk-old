# -*- coding: utf-8 -*-
"""
Пульт для телефона: страница и WebSocket на Tailscale-адресе этого ПК.
Внутри WebSocket ходят те же пакеты, что и у Центра Управления (кадры в JPEG).
"""

from __future__ import annotations

import base64
import hashlib
import json
import socket
import struct
import threading

from src.client.web_page import PAGE
from src.common.protocol import HEADER_STRUCT, recv_exact, recv_packet, send_packet
from src.common.transfer import tune_socket

# Телефону доступны только экран и ввод
ALLOWED = frozenset(("ping", "auth_plain", "hb", "start_stream", "update_stream", "stop_stream", "mouse", "key", "frame_ack",
                     "request_keyframe"))
MAX_MESSAGE = 1024 * 1024


class WebRemote:
    def __init__(self, server, ip: str, port: int):
        self.server, self.ip, self.port = server, ip, port
        self._sock = None

    def start(self) -> bool:
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind((self.ip, self.port))
            sock.listen(16)
        except OSError:
            return False
        self._sock = sock
        threading.Thread(target=self._accept, args=(sock,), daemon=True).start()
        return True

    def stop(self):
        sock, self._sock = self._sock, None
        if sock:
            sock.close()

    def _accept(self, listener):
        while self._sock is listener:
            try:
                conn, addr = listener.accept()
            except OSError:
                if self._sock is not listener:
                    return
                continue
            threading.Thread(target=self._serve, args=(conn, addr), daemon=True).start()

    def _serve(self, conn, addr):
        try:
            conn.settimeout(10)
            tune_socket(conn)
            raw = b""
            while b"\r\n\r\n" not in raw:
                part = conn.recv(4096)
                if not part or len(raw) > 32768:
                    return
                raw += part
            lines = raw.split(b"\r\n\r\n", 1)[0].decode("latin-1").split("\r\n")
            path = (lines[0].split(" ") + ["", ""])[1]
            headers = {}
            for line in lines[1:]:
                name, _, value = line.partition(":")
                headers[name.strip().lower()] = value.strip()
            # Чужой сайт, открытый в браузере, не должен получить доступ к этому ПК
            if not self._host_ok(headers.get("host", "")):
                self._reply(conn, "403 Forbidden", "text/plain", b"Unknown host")
            elif headers.get("upgrade", "").lower() == "websocket":
                if headers.get("origin", "") != "http://" + headers["host"]:
                    self._reply(conn, "403 Forbidden", "text/plain", b"Bad origin")
                    return
                self._websocket(conn, addr, headers.get("sec-websocket-key", ""))
            elif path.split("?")[0] == "/":
                page = PAGE.replace("{{HOST}}", json.dumps(self.server.hostname).replace("<", "\\u003c"))
                self._reply(conn, "200 OK", "text/html; charset=utf-8", page.encode("utf-8"))
            else:
                self._reply(conn, "404 Not Found", "text/plain", b"Not found")
        except (OSError, ValueError, struct.error):
            pass
        finally:
            conn.close()

    def _host_ok(self, host: str) -> bool:
        name = host.rsplit(":", 1)[0].lower()
        own = self.server.hostname.lower()
        return name in (self.ip, own) or (name.startswith(own + ".") and name.endswith(".ts.net"))

    @staticmethod
    def _reply(conn, status, ctype, body):
        head = ("HTTP/1.1 %s\r\nContent-Type: %s\r\nContent-Length: %d\r\nCache-Control: no-store\r\n"
                "X-Frame-Options: DENY\r\nConnection: close\r\n\r\n" % (status, ctype, len(body)))
        conn.sendall(head.encode("latin-1") + body)

    def _websocket(self, conn, addr, key):
        accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
        conn.sendall(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                     b"Sec-WebSocket-Accept: " + accept + b"\r\n\r\n")
        conn.settimeout(None)
        inner, outer = socket.socketpair()
        self.server.add_session(inner, addr, from_web=True)
        lock = threading.Lock()

        def to_browser():
            while True:
                pkt = recv_packet(outer)
                if pkt is None:
                    break
                head = json.dumps(pkt[0], ensure_ascii=False).encode("utf-8")
                try:
                    with lock:
                        conn.sendall(_ws_frame(2, HEADER_STRUCT.pack(len(head), len(pkt[1])) + head + pkt[1]))
                except OSError:
                    break
            for s in (conn, outer):
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

        threading.Thread(target=to_browser, daemon=True).start()
        try:
            while True:
                msg = _ws_read(conn, lock)
                if msg is None:
                    break
                header = json.loads(msg.decode("utf-8"))
                if header.get("type") in ALLOWED and not send_packet(outer, header):
                    break
        finally:
            outer.close()


def _ws_frame(opcode: int, data: bytes) -> bytes:
    n = len(data)
    if n < 126:
        head = struct.pack("!BB", 0x80 | opcode, n)
    elif n < 65536:
        head = struct.pack("!BBH", 0x80 | opcode, 126, n)
    else:
        head = struct.pack("!BBQ", 0x80 | opcode, 127, n)
    return head + data


def _ws_read(conn, lock):
    """Читает одно сообщение целиком; на ping отвечает сам. None - соединение закрыто."""
    message = b""
    while True:
        head = recv_exact(conn, 2)
        if head is None:
            return None
        fin, opcode, n = head[0] & 0x80, head[0] & 15, head[1] & 127
        if n > 125:
            ext = recv_exact(conn, 2 if n == 126 else 8)
            if ext is None:
                return None
            n = int.from_bytes(ext, "big")
        if not head[1] & 0x80 or n + len(message) > MAX_MESSAGE:
            return None
        mask = recv_exact(conn, 4)
        data = recv_exact(conn, n) if n else b""
        if mask is None or data is None:
            return None
        data = bytes(b ^ mask[i & 3] for i, b in enumerate(data))
        if opcode == 8:
            return None
        if opcode == 9:
            with lock:
                conn.sendall(_ws_frame(10, data))
        elif opcode in (0, 1, 2):
            message += data
            if fin:
                return message
