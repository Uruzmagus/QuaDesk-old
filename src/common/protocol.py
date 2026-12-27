# -*- coding: utf-8 -*-
"""
Бинарно-JSON протокол обмена пакетами QuaDesk поверх TCP.
Формат пакета:
  [4 байта: длина JSON-заголовка (uint32 BE)]
  [4 байта: длина бинарного payload (uint32 BE)]
  [JSON-заголовок в UTF-8]
  [Бинарный payload (опционально: кадр JPEG или чанк файла)]
"""

from __future__ import annotations

import json
import socket
import struct
import threading
from typing import Any, Optional

HEADER_STRUCT = struct.Struct("!II")
MAX_HEADER_SIZE = 10 * 1024 * 1024      # 10 МБ
MAX_PAYLOAD_SIZE = 64 * 1024 * 1024     # 64 МБ на один пакет


def recv_exact(sock: socket.socket, n: int) -> Optional[bytes]:
    """Читает ровно n байт из сокета или возвращает None при разрыве."""
    buf = bytearray()
    while len(buf) < n:
        try:
            chunk = sock.recv(n - len(buf))
        except (ConnectionError, OSError):
            return None
        if not chunk:
            return None
        buf.extend(chunk)
    return bytes(buf)


def send_packet(
    sock: socket.socket,
    header: dict[str, Any],
    payload: bytes = b"",
    lock: Optional[threading.Lock] = None,
) -> bool:
    """Отправляет пакет (JSON заголовок + бинарный payload) потокобезопасно."""
    try:
        header_bytes = json.dumps(header, ensure_ascii=False).encode("utf-8")
        prefix = HEADER_STRUCT.pack(len(header_bytes), len(payload))
        if lock is not None:
            with lock:
                sock.sendall(prefix)
                sock.sendall(header_bytes)
                if payload:
                    sock.sendall(payload)
        else:
            sock.sendall(prefix)
            sock.sendall(header_bytes)
            if payload:
                sock.sendall(payload)
        return True
    except (ConnectionError, OSError):
        return False


def recv_packet(sock: socket.socket, limit: int = 0) -> Optional[tuple[dict[str, Any], bytes]]:
    """Принимает один пакет из сокета и возвращает (header_dict, payload_bytes)."""
    prefix = recv_exact(sock, HEADER_STRUCT.size)
    if prefix is None:
        return None
    header_len, payload_len = HEADER_STRUCT.unpack(prefix)
    if header_len > (limit or MAX_HEADER_SIZE) or payload_len > (limit or MAX_PAYLOAD_SIZE):
        return None
    header_bytes = recv_exact(sock, header_len)
    if header_bytes is None:
        return None
    payload = b""
    if payload_len > 0:
        payload_data = recv_exact(sock, payload_len)
        if payload_data is None:
            return None
        payload = payload_data
    try:
        header = json.loads(header_bytes.decode("utf-8"))
        return header, payload
    except Exception:
        return None
