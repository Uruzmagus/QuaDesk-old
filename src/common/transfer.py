# -*- coding: utf-8 -*-
"""
Передача файлов и папок QuaDesk v2. Каждая передача идёт по своему TCP-соединению.

- докачка после обрыва: данные копятся в "<имя>.<ключ>.tgpart";
- проверка SHA-256 каждого файла, при несовпадении файл передаётся заново;
- итоговое имя появляется только после полной проверки;
- существующие файлы не перезаписываются: создаётся "имя (2)".

Обмен (S - отправитель, R - получатель):
  S offer            R offer_ok | error
  для каждого файла: S file -> R have{offset, sha} -> S begin{offset} data... end{sha}
                     -> R file_ok | file_bad
  S done             R done_ok{saved}
"""

from __future__ import annotations

import hashlib
import os
import shutil
import socket
import threading
import time
from pathlib import Path
from typing import Callable, Optional

from src.common.lang import tr
from src.common import auth
from src.common.protocol import recv_packet, send_packet

CHUNK = 512 * 1024
IO_TIMEOUT = 45.0
PART_SUFFIX = ".tgpart"
RETRY_DELAYS = (1, 2, 4, 8, 15)


class TransferError(Exception):
    """Ошибка, при которой повторять передачу бессмысленно."""


class TransferCancelled(TransferError):
    pass


class PasswordNeeded(TransferError):
    """Без верного пароля повторять незачем. target - peer_id агента, reason - как в auth.AuthRequired."""

    def __init__(self, cause: auth.AuthRequired):
        super().__init__(str(cause))
        self.target, self.reason = cause.target, cause.reason


class LinkLost(Exception):
    """Обрыв связи: передачу можно продолжить с того же места."""


ProgressFn = Callable[[int, int], None]


def _check(cancel: Optional[threading.Event]) -> None:
    if cancel is not None and cancel.is_set():
        raise TransferCancelled(tr("Передача отменена"))


def _send(sock, header: dict, payload: bytes = b"") -> None:
    if not send_packet(sock, header, payload):
        raise LinkLost(tr("Связь прервана при отправке"))


def _recv(sock, *expected: str):
    pkt = recv_packet(sock)
    if pkt is None:
        raise LinkLost(tr("Связь прервана"))
    header, payload = pkt
    kind = header.get("type")
    if kind == "cancel":
        raise TransferCancelled(tr("Передача отменена отправителем"))
    if kind == "error":
        raise TransferError(header.get("message") or tr("Ошибка на другой стороне"))
    if expected and kind not in expected:
        raise TransferError(tr("Неожиданный ответ: %s") % kind)
    return header, payload


def _hash_prefix(path: Path, length: int, cancel=None):
    h = hashlib.sha256()
    left = length
    with open(path, "rb") as fp:
        while left > 0:
            _check(cancel)
            block = fp.read(min(CHUNK, left))
            if not block:
                break
            h.update(block)
            left -= len(block)
    return h, length - left


def unique_path(path: Path) -> Path:
    """Свободное имя: "отчёт.txt" -> "отчёт (2).txt"."""
    if not path.exists():
        return path
    n = 2
    while True:
        cand = path.with_name("%s (%d)%s" % (path.stem, n, path.suffix))
        if not cand.exists():
            return cand
        n += 1


def _reject_unsafe_name(name: str) -> None:
    # Имя приходит по сети: не даём выйти за пределы папки назначения
    if not name or name in (".", "..") or any(c in name for c in '\\/:*?"<>|\0'):
        raise TransferError(tr("Недопустимое имя файла: %r") % name)


def _safe_join(root: Path, rel: str) -> Path:
    parts = rel.split("/")
    for part in parts:
        _reject_unsafe_name(part)
    return root.joinpath(*parts)


def scan_source(path: Path):
    """Возвращает (файлы[(rel, путь, размер)], пустые_папки, общий_размер)."""
    if path.is_file():
        size = path.stat().st_size
        return [("", path, size)], [], size
    files, empty, total = [], [], 0

    def _fail(err):
        raise TransferError(tr("Нет доступа к папке: %s") % err.filename)

    for root, dirs, names in os.walk(str(path), onerror=_fail):
        base = Path(root)
        if not dirs and not names and base != path:
            empty.append(base.relative_to(path).as_posix())
        for name in names:
            full = base / name
            size = full.stat().st_size
            files.append((full.relative_to(path).as_posix(), full, size))
            total += size
    return files, empty, total


def transfer_key(path: Path, files, total: int) -> str:
    """Один и тот же источник даёт один ключ, поэтому докачка переживает перезапуск."""
    h = hashlib.sha256(str(path).lower().encode("utf-8", "replace"))
    h.update(str(total).encode())
    for rel, full, size in files:
        h.update(("%s|%d|%d" % (rel, size, full.stat().st_mtime_ns)).encode("utf-8", "replace"))
    return h.hexdigest()[:12]


# --------------------------------------------------------------- отправитель

def send_path(sock, path: Path, dest: dict, progress: Optional[ProgressFn] = None,
              cancel: Optional[threading.Event] = None) -> str:
    """Отправляет файл/папку. dest: dest_dir | drop_x, drop_y. Возвращает путь у получателя."""
    try:
        return _send_path(sock, path, dest, progress, cancel)
    except TransferCancelled:
        send_packet(sock, {"type": "cancel"})  # получатель уберёт недокачанное
        raise


def _send_path(sock, path, dest, progress, cancel) -> str:
    path = Path(path)
    if not path.exists():
        raise TransferError(tr("Файл не найден: %s") % path)
    files, empty, total = scan_source(path)
    name = path.name or path.drive.replace(":", "") or "disk"
    offer = {"type": "offer", "name": name, "is_dir": path.is_dir(), "total": total,
             "count": len(files), "key": transfer_key(path, files, total)}
    offer.update(dest)
    _send(sock, offer)
    _recv(sock, "offer_ok")
    done = 0
    for rel in empty:
        _send(sock, {"type": "mkdir", "rel": rel})
    for rel, full, size in files:
        for attempt in (1, 2):
            try:
                ok = _send_file(sock, rel, full, size, done, total, progress, cancel)
            except OSError as e:
                if isinstance(e, (ConnectionError, socket.timeout)):
                    raise LinkLost(str(e))
                raise TransferError(tr("Не удалось прочитать %s: %s") % (full.name, e))
            if ok:
                break
            if attempt == 2:
                raise TransferError(tr("Контрольная сумма не совпала дважды: %s") % full.name)
        done += size
    _check(cancel)
    _send(sock, {"type": "done"})
    return str(_recv(sock, "done_ok")[0].get("saved", ""))


def _send_file(sock, rel, full: Path, size, done, total, progress, cancel) -> bool:
    _check(cancel)
    mtime = full.stat().st_mtime
    _send(sock, {"type": "file", "rel": rel, "size": size, "mtime": mtime})
    have = _recv(sock, "have")[0]
    offset = int(have.get("offset", 0))
    digest = hashlib.sha256()
    if 0 < offset <= size:
        digest, got = _hash_prefix(full, offset, cancel)
        if got != offset or digest.hexdigest() != have.get("sha"):
            offset, digest = 0, hashlib.sha256()
    else:
        offset = 0
    _send(sock, {"type": "begin", "offset": offset})
    pos = offset
    if progress:
        progress(done + pos, total)
    with open(full, "rb") as fp:
        fp.seek(offset)
        while pos < size:
            _check(cancel)
            block = fp.read(min(CHUNK, size - pos))
            if not block:
                raise TransferError(tr("Файл изменился во время передачи: %s") % full.name)
            digest.update(block)
            _send(sock, {"type": "data"}, block)
            pos += len(block)
            if progress:
                progress(done + pos, total)
    _send(sock, {"type": "end", "sha": digest.hexdigest()})
    return _recv(sock, "file_ok", "file_bad")[0]["type"] == "file_ok"


# ---------------------------------------------------------------- получатель

_active_parts: set = set()
_active_lock = threading.Lock()


def receive_path(sock, offer: dict, dest_dir: Path, progress: Optional[ProgressFn] = None,
                 cancel: Optional[threading.Event] = None) -> Path:
    """Принимает файл/папку по уже прочитанному offer. Об ошибке сообщает и другой стороне."""
    try:
        return _receive(sock, offer, Path(dest_dir), progress, cancel)
    except LinkLost:
        raise
    except TransferError as e:
        send_packet(sock, {"type": "error", "message": str(e)})
        raise
    except OSError as e:
        msg = tr("Не удалось записать файл: %s") % (e.strerror or e)
        send_packet(sock, {"type": "error", "message": msg})
        raise TransferError(msg)


def _receive(sock, offer, dest_dir: Path, progress, cancel) -> Path:
    name = str(offer.get("name", ""))
    key = str(offer.get("key", ""))
    _reject_unsafe_name(name)
    if not (key.isalnum() and len(key) <= 64):
        raise TransferError(tr("Недопустимый ключ передачи"))
    is_dir = bool(offer.get("is_dir"))
    total = int(offer.get("total", 0))
    if not dest_dir.is_dir():
        raise TransferError(tr("Папка назначения не существует: %s") % dest_dir)
    part = dest_dir / ("%s.%s%s" % (name, key, PART_SUFFIX))
    lock_key = str(part).lower()

    # После обрыва старое соединение может ещё закрываться: немного ждём
    deadline = time.monotonic() + 20
    while True:
        with _active_lock:
            if lock_key not in _active_parts:
                _active_parts.add(lock_key)
                break
        if time.monotonic() > deadline:
            raise TransferError(tr("Этот файл уже передаётся в ту же папку"))
        _check(cancel)
        time.sleep(0.2)
    try:
        existing = _size_of(part)
        free = shutil.disk_usage(str(dest_dir)).free
        if total - existing > free - 50 * 1024 * 1024:
            raise TransferError(tr("Не хватает места на диске: нужно %d МБ, свободно %d МБ")
                                % ((total - existing) // 2 ** 20, free // 2 ** 20))
        if is_dir:
            part.mkdir(exist_ok=True)
        _send(sock, {"type": "offer_ok"})
        done = 0
        files_ok = 0
        while True:
            _check(cancel)
            header, _ = _recv(sock, "file", "mkdir", "done")
            kind = header["type"]
            if kind == "done":
                break
            rel = str(header.get("rel", ""))
            if is_dir != bool(rel):
                raise TransferError(tr("Неверная структура передачи"))
            target = _safe_join(part, rel) if is_dir else part
            if kind == "mkdir":
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            size = int(header.get("size", 0))
            if _receive_file(sock, target, size, header.get("mtime"), done, total, progress, cancel):
                done += size
                files_ok += 1
        if files_ok != int(offer.get("count", files_ok)):
            raise TransferError(tr("Получены не все файлы"))
        with _active_lock:
            final = unique_path(dest_dir / name)
            os.rename(str(part), str(final))
        send_packet(sock, {"type": "done_ok", "saved": str(final)})
        return final
    except TransferCancelled:
        # Убираем только собственный недокачанный кусок
        if part.is_dir():
            shutil.rmtree(str(part), ignore_errors=True)
        elif part.exists():
            part.unlink()
        raise
    finally:
        with _active_lock:
            _active_parts.discard(lock_key)


def _size_of(path: Path) -> int:
    if path.is_file():
        return path.stat().st_size
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.is_dir() else 0


def _receive_file(sock, target: Path, size, mtime, done, total, progress, cancel) -> bool:
    offset, digest = 0, hashlib.sha256()
    if target.exists():
        have = target.stat().st_size
        if have <= size:
            digest, offset = _hash_prefix(target, have, cancel)
    _send(sock, {"type": "have", "offset": offset, "sha": digest.hexdigest()})
    begin = _recv(sock, "begin")[0]
    if int(begin.get("offset", 0)) != offset:
        offset, digest = 0, hashlib.sha256()
    pos = offset
    with open(target, "r+b" if target.exists() else "wb") as fp:
        fp.seek(offset)
        fp.truncate()
        while True:
            _check(cancel)
            header, block = _recv(sock, "data", "end")
            if header["type"] == "end":
                break
            pos += len(block)
            if pos > size:
                raise TransferError(tr("Получено больше данных, чем заявлено"))
            fp.write(block)
            digest.update(block)
            if progress:
                progress(done + pos, total)
    if pos != size or digest.hexdigest() != header.get("sha"):
        target.unlink()
        _send(sock, {"type": "file_bad"})
        return False
    try:
        if mtime:
            os.utime(str(target), (float(mtime), float(mtime)))
    except (OSError, ValueError):
        pass
    _send(sock, {"type": "file_ok"})
    return True


# ------------------------------------------------------------ соединения

def tune_socket(sock: socket.socket) -> None:
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)
    try:
        sock.ioctl(socket.SIO_KEEPALIVE_VALS, (1, 8000, 2000))
    except (AttributeError, OSError):
        pass


def finish_socket(sock: socket.socket, timeout: float = 5.0) -> None:
    """Даёт другой стороне дочитать последний ответ.

    Если закрыть сокет, пока другой поток ждёт на нём данные или в нём остались
    непрочитанные, Windows обрывает соединение и отправленный ответ теряется."""
    try:
        sock.shutdown(socket.SHUT_WR)
        until = time.monotonic() + timeout
        while True:
            left = until - time.monotonic()
            if left <= 0:
                return
            sock.settimeout(left)
            if not sock.recv(65536):
                return
    except OSError:
        pass


def open_agent_socket(route: dict, timeout: float = 5.0) -> socket.socket:
    """route: ip, port и необязательно bridge_ip, bridge_port."""
    ip, port = route["ip"], int(route["port"])
    bridge = route.get("bridge_ip") or ""
    try:
        sock = socket.create_connection(
            (bridge or ip, int(route.get("bridge_port") or port) if bridge else port), timeout=timeout)
    except OSError as e:
        raise LinkLost(tr("Нет связи с %s: %s") % (bridge or ip, e))
    try:
        tune_socket(sock)
        ticket = route.get("ticket") or ""
        if bridge:
            auth.login(sock, bridge)
            _send(sock, {"type": "bridge_connect", "target_ip": ip, "target_port": port})
            _recv(sock, "bridge_ready")
        auth.login(sock, "%s@%s" % (ip, bridge) if bridge else ip, ticket)
        sock.settimeout(IO_TIMEOUT)
        return sock
    except auth.AuthRequired as e:
        sock.close()
        raise PasswordNeeded(e)
    except OSError as e:
        sock.close()
        raise LinkLost(tr("Нет связи с %s: %s") % (bridge or ip, e))
    except BaseException:
        sock.close()
        raise


def with_retries(route: dict, action: Callable[[socket.socket], object],
                 cancel: Optional[threading.Event] = None,
                 on_retry: Optional[Callable[[int, str], None]] = None):
    """Выполняет action(sock), при обрыве связи переподключается и продолжает."""
    attempt = 0
    while True:
        started = time.monotonic()
        try:
            sock = open_agent_socket(route)
            try:
                return action(sock)
            finally:
                sock.close()
        except LinkLost as e:
            if time.monotonic() - started > 60:
                attempt = 0
            if attempt >= len(RETRY_DELAYS):
                raise TransferError(str(e))
            delay = RETRY_DELAYS[attempt]
            attempt += 1
            if on_retry:
                on_retry(attempt, str(e))
            if cancel is not None and cancel.wait(delay):
                raise TransferCancelled(tr("Передача отменена"))
            if cancel is None:
                time.sleep(delay)
