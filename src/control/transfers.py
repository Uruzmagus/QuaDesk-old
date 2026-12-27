# -*- coding: utf-8 -*-
"""Очередь передач Центра Управления: загрузка, скачивание, прямая пересылка между ПК."""

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PyQt6.QtCore import QObject, pyqtSignal

from src.common.lang import tr
from src.common import transfer
from src.common.protocol import recv_packet, send_packet
from src.common.transfer import LinkLost, TransferCancelled, TransferError

PARALLEL = 3


class Job:
    def __init__(self, title: str):
        self.title = title
        self.sent, self.total = 0, 0
        self.state = "queued"  # queued | active | retry | done | failed | cancelled
        self.cancel = threading.Event()

    def progress(self, sent: int, total: int):
        self.sent, self.total, self.state = sent, total, "active"


class TransferManager(QObject):
    finished = pyqtSignal(str, bool)  # сообщение, успех
    clipboard_file_ready = pyqtSignal(str, str)

    def __init__(self):
        super().__init__()
        self._pool = ThreadPoolExecutor(PARALLEL, thread_name_prefix="transfer")
        self._lock = threading.Lock()
        self._jobs: list = []
        self._last = (0.0, 0)
        self._speed = 0.0

    # ----------------------------------------------------------- задания

    def upload(self, local_path: str, peer, dest: dict):
        name = Path(local_path).name
        if not peer.supports("files2"):
            threading.Thread(target=peer.v1_upload, args=(local_path,), kwargs=dest, daemon=True).start()
            return
        self._submit(f"{name} → {peer.hostname}", lambda job: transfer.with_retries(
            peer.route, lambda s: transfer.send_path(s, Path(local_path), dest, job.progress, job.cancel),
            job.cancel, lambda *_: setattr(job, "state", "retry")))

    def download(self, peer, remote_path: str, local_dir: str, clipboard_batch: str = ""):
        name = remote_path.rstrip("\\").rsplit("\\", 1)[-1]
        if not peer.supports("files2"):
            peer.v1_download(remote_path, local_dir, clipboard_batch)
            return

        def work(job):
            def pull(sock):
                if not send_packet(sock, {"type": "pull", "path": remote_path}):
                    raise LinkLost(tr("Связь прервана"))
                offer = transfer._recv(sock, "offer")[0]
                return transfer.receive_path(sock, offer, Path(local_dir), job.progress, job.cancel)

            saved = transfer.with_retries(peer.route, pull, job.cancel, lambda *_: setattr(job, "state", "retry"))
            if clipboard_batch:
                self.clipboard_file_ready.emit(clipboard_batch, str(saved))

        self._submit(tr("{0}: {1} → этот ПК").format(name, peer.hostname), work, quiet=bool(clipboard_batch))

    def cross(self, source, remote_path: str, target, dest: dict):
        name = remote_path.rstrip("\\").rsplit("\\", 1)[-1]
        if not (source.supports("files2") and target.supports("files2")):
            source.v1_relay(remote_path, target, dest)
            return

        def work(job):
            if target.ip.startswith("127.") or not self._push_direct(job, source, remote_path, target, dest):
                self._relay(job, source, remote_path, target, dest)

        self._submit(f"{name}: {source.hostname} → {target.hostname}", work)

    # -------------------------------------------------------- выполнение

    def _submit(self, title, work, quiet=False):
        job = Job(title)
        with self._lock:
            self._jobs.append(job)
        self._pool.submit(self._execute, job, work, quiet)

    def _execute(self, job, work, quiet):
        try:
            if job.cancel.is_set():
                raise TransferCancelled()
            job.state = "active"
            work(job)
            job.state = "done"
            if not quiet:
                self.finished.emit(job.title, True)
        except TransferCancelled:
            job.state = "cancelled"
            self.finished.emit(tr("Отменено: {0}").format(job.title), False)
        except Exception as e:
            job.state = "failed"
            self.finished.emit(f"{job.title}: {e}", False)
        finally:
            with self._lock:
                self._jobs.remove(job)

    @staticmethod
    def _push_direct(job, source, path, target, dest) -> bool:
        """Источник сам отправляет файл получателю. False - он его не видит."""
        route = target.route
        if target.supports("password"):
            # Пароль получателя источнику не отдаём, только пропуск на этот файл
            with transfer.open_agent_socket(route) as sock:
                transfer._send(sock, {"type": "ticket", "dest": dest})
                route["ticket"] = transfer._recv(sock, "ticket")[0]["ticket"]
        with transfer.open_agent_socket(source.route) as sock:
            sock.settimeout(1.0)
            send_packet(sock, {"type": "push", "path": path, "route": route, "dest": dest,
                               "expect": target.info.get("hostname")})
            stop = threading.Event()

            def watch():
                while not stop.wait(0.2):
                    if job.cancel.is_set():
                        send_packet(sock, {"type": "cancel"})
                        return

            sock.settimeout(None)
            threading.Thread(target=watch, daemon=True).start()
            try:
                while True:
                    pkt = recv_packet(sock)
                    if job.cancel.is_set():
                        raise TransferCancelled()
                    if pkt is None:
                        raise TransferError(tr("Связь с {0} прервана").format(source.hostname))
                    header = pkt[0]
                    kind = header.get("type")
                    if kind == "progress":
                        job.progress(header["sent"], header["total"])
                    elif kind == "unreachable":
                        return False
                    elif kind == "done":
                        return True
                    elif kind == "error":
                        raise TransferError(header.get("message", tr("ошибка")))
            finally:
                stop.set()

    def _relay(self, job, source, path, target, dest):
        """ПК не видят друг друга: пакеты идут через Центр, на диск ничего не пишем."""

        def once(src):
            if not send_packet(src, {"type": "pull", "path": path}):
                raise LinkLost(tr("Связь прервана"))
            offer = transfer._recv(src, "offer")[0]
            offer.update(dest)
            total = int(offer.get("total", 0))
            with transfer.open_agent_socket(target.route) as dst:
                transfer._send(dst, offer)
                result = {}

                def back():
                    # Ответы получателя -> источнику
                    while True:
                        pkt = recv_packet(dst)
                        if pkt is None:
                            break
                        if pkt[0].get("type") in ("done_ok", "error"):
                            result.update(pkt[0])
                        if not send_packet(src, *pkt):
                            break
                        if result:
                            break
                    try:
                        src.shutdown(2)
                    except OSError:
                        pass

                t = threading.Thread(target=back, daemon=True)
                t.start()
                base = pos = size = 0
                while True:
                    if job.cancel.is_set():
                        send_packet(dst, {"type": "cancel"})
                        raise TransferCancelled()
                    pkt = recv_packet(src)
                    if pkt is None:
                        break
                    kind = pkt[0].get("type")
                    if kind == "file":
                        base += size
                        size, pos = int(pkt[0]["size"]), 0
                    elif kind == "begin":
                        pos = int(pkt[0]["offset"])
                    elif kind == "data":
                        pos += len(pkt[1])
                    elif kind == "error":
                        raise TransferError(pkt[0].get("message", tr("ошибка")))
                    job.progress(base + pos, total)
                    if not send_packet(dst, *pkt):
                        break
                t.join(5)
            if result.get("type") == "error":
                raise TransferError(result.get("message", tr("ошибка")))
            if result.get("type") != "done_ok":
                raise LinkLost(tr("Связь прервана"))

        transfer.with_retries(source.route, once, job.cancel, lambda *_: setattr(job, "state", "retry"))

    # ------------------------------------------------------------- состояние

    def cancel_all(self):
        with self._lock:
            for job in self._jobs:
                job.cancel.set()

    def snapshot(self):
        """(текст, процент) для строки состояния или None, если передач нет."""
        with self._lock:
            jobs = list(self._jobs)
        if not jobs:
            self._last, self._speed = (0.0, 0), 0.0
            return None
        sent, total = sum(j.sent for j in jobs), sum(j.total for j in jobs)
        now = time.monotonic()
        if self._last[0]:
            rate = max(0, sent - self._last[1]) / max(0.05, now - self._last[0])
            self._speed = self._speed * 0.7 + rate * 0.3
        self._last = (now, sent)
        first = next((j for j in jobs if j.state in ("active", "retry")), jobs[0])
        text = first.title + (tr("  и ещё {0}").format(len(jobs) - 1) if len(jobs) > 1 else "")
        if first.state == "retry":
            text += tr("  — нет связи, продолжу")
        elif self._speed > 1024:
            text += tr("  {0:.1f} МБ/с").format(self._speed / 2 ** 20)
        return text, int(sent * 100 / total) if total else 0
