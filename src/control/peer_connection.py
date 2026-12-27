# -*- coding: utf-8 -*-
"""
Подключение Центра Управления к одному ПК: видео, звук, ввод, буфер обмена.
После обрыва само переподключается. Файлы передаёт TransferManager по отдельным
соединениям; методы _v1_* нужны только для агентов версии 1.x.
"""

import os
import queue
import socket
import tempfile
import threading
import time
import uuid
import zipfile
from pathlib import Path
from typing import Optional

import av
from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtGui import QImage, QPainter

from src.common.lang import tr
from src.common.config import DEFAULT_PORT, FILE_CHUNK_SIZE
from src.common.protocol import recv_packet, send_packet
from src.common.transfer import LinkLost, PasswordNeeded, TransferError, open_agent_socket
from src.control.audio_player import AudioPlayer

RECONNECT_DELAYS = (0.5, 1, 2, 4, 8, 15)
DEAD_AFTER = 15.0


class PeerConnection(QObject):
    connected_signal = pyqtSignal(dict)
    state_signal = pyqtSignal(str)  # текст для экрана плитки; "" - связь есть
    frame_ready = pyqtSignal()
    cursor_signal = pyqtSignal(int, int, str)
    stats_signal = pyqtSignal(dict)
    dir_listing_signal = pyqtSignal(dict)
    screen_file_grabbed_signal = pyqtSignal(dict)
    clipboard_data_signal = pyqtSignal(dict)
    transfer_progress_signal = pyqtSignal(str, str, int, int)
    transfer_complete_signal = pyqtSignal(str, str)
    clipboard_file_ready = pyqtSignal(str, str)
    error_signal = pyqtSignal(str)
    password_needed = pyqtSignal(str, str)  # peer_id агента или моста, причина

    def __init__(self, hostname: str, ip: str, port: int = DEFAULT_PORT, bridge_ip: Optional[str] = None,
                 bridge_port: Optional[int] = None, bridge_hostname: str = ""):
        super().__init__()
        self.hostname, self.ip, self.port = hostname, ip, port
        self.bridge_ip = (bridge_ip or "").strip()
        self.bridge_port = bridge_port or port
        self.bridge_hostname = (bridge_hostname or "").strip()
        self.peer_id = f"{self.ip}@{self.bridge_ip}" if self.bridge_ip else self.ip

        self.sock: Optional[socket.socket] = None
        self.running = False
        self.is_connected = False
        self.info: dict = {}
        self.features: frozenset = frozenset()
        self.remote_width, self.remote_height = 1920, 1080
        self.mon_left = self.mon_top = 0
        self.monitors_count = self.current_monitor = 1
        self.fps_shown = 0

        self._stream = {"fps": 60, "quality": 75, "max_width": 0}
        self._audio_on = False
        self._player: Optional[AudioPlayer] = None
        self._out: queue.SimpleQueue = queue.SimpleQueue()
        self._stop = threading.Event()
        self._password_ready = threading.Event()
        self._last_rx = 0.0
        self._decoder = None
        self._canvas: Optional[QImage] = None  # собранная картинка для JPEG-заплаток
        self._frame_lock = threading.Lock()
        self._latest: Optional[QImage] = None
        self._frame_pending = False
        self._frames = 0

        self._downloads: dict = {}
        self._downloads_lock = threading.Lock()
        self._v1_upload_lock = threading.Lock()

    @property
    def route(self) -> dict:
        return {"ip": self.ip, "port": self.port, "bridge_ip": self.bridge_ip, "bridge_port": self.bridge_port}

    def supports(self, feature: str) -> bool:
        return feature in self.features

    # ------------------------------------------------------------- соединение

    def connect_to_peer(self, fps: int, quality: int, max_width: int):
        if self.running:
            return
        self._stream = {"fps": fps, "quality": quality, "max_width": max_width}
        self.running = True
        threading.Thread(target=self._run, daemon=True).start()

    def disconnect_from_peer(self):
        self.running = False
        self.is_connected = False
        self._stop.set()
        self._password_ready.set()
        self._close()
        if self._player:
            self._player.stop()
            self._player = None

    def retry_login(self):
        self._password_ready.set()

    def _close(self):
        sock, self.sock = self.sock, None
        if sock:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            sock.close()

    def _run(self):
        attempt = 0
        self.state_signal.emit(tr("Подключение…"))
        while self.running:
            started = time.monotonic()
            reason = ""
            try:
                sock = open_agent_socket(self.route)
                sock.settimeout(None)
                self.sock = sock
                self._session(sock)
            except PasswordNeeded as e:
                # Сами не повторяем: каждая попытка с неверным паролем приближает блокировку
                self._password_ready.clear()
                self.state_signal.emit(str(e))
                if e.reason in ("", "wrong"):
                    self.password_needed.emit(e.target, e.reason)
                self._password_ready.wait()
                if self.running:
                    self.state_signal.emit(tr("Подключение…"))
                continue
            except (LinkLost, TransferError) as e:
                reason = str(e)
            except Exception as e:
                reason = str(e)
            self.is_connected = False
            self._close()
            if not self.running:
                break
            if time.monotonic() - started > 20:
                attempt = 0
            delay = RECONNECT_DELAYS[min(attempt, len(RECONNECT_DELAYS) - 1)]
            attempt += 1
            self.state_signal.emit(tr("Связь потеряна, переподключаюсь…") + (f"\n{reason}" if reason else ""))
            self._stop.wait(delay)

    def _session(self, sock):
        out = self._out = queue.SimpleQueue()
        self._decoder = None
        self._canvas = None
        self._last_rx = time.monotonic()
        if not send_packet(sock, {"type": "ping"}):
            return
        threading.Thread(target=self._sender, args=(sock, out), daemon=True).start()
        threading.Thread(target=self._watchdog, args=(sock,), daemon=True).start()
        try:
            while self.running:
                pkt = recv_packet(sock)
                if pkt is None:
                    break
                self._last_rx = time.monotonic()
                self._process(*pkt)
        finally:
            out.put(None)

    @staticmethod
    def _sender(sock, out):
        """Отправка в отдельном потоке: медленная сеть не подвешивает окно."""
        while True:
            item = out.get()
            if item is None or not send_packet(sock, *item):
                return

    def _watchdog(self, sock):
        while self.running and self.sock is sock:
            time.sleep(1)
            self.fps_shown, self._frames = self._frames, 0
            if int(time.monotonic()) % 4 == 0:
                self._out.put(({"type": "hb"} if self.supports("hb") else {"type": "ping"}, b""))
            if time.monotonic() - self._last_rx > DEAD_AFTER:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                return

    def send(self, header: dict, payload: bytes = b"") -> bool:
        if not self.is_connected:
            return False
        self._out.put((header, payload))
        return True

    # --------------------------------------------------------- экран и звук

    def update_stream_settings(self, fps=None, quality=None, max_width=None, monitor_index=None):
        for name, value in (("fps", fps), ("quality", quality), ("max_width", max_width)):
            if value is not None:
                self._stream[name] = value
        if monitor_index is not None:
            self.current_monitor = monitor_index
        self.send(dict(self._stream_message(), type="update_stream"))

    def _stream_message(self) -> dict:
        msg = dict(self._stream, monitor_index=self.current_monitor)
        if not self.supports("h264"):
            # JPEG в родном разрешении на 60 к/с сеть не вынесет
            msg["fps"] = min(msg["fps"], 25)
            msg["max_width"] = min(msg["max_width"] or 1920, 1920)
        return msg

    def set_audio(self, on: bool):
        self._audio_on = on
        if not on and self._player:
            self._player.stop()
            self._player = None
        self.send({"type": "audio", "on": on})

    def take_frame(self) -> Optional[QImage]:
        with self._frame_lock:
            self._frame_pending = False
            return self._latest

    def _publish(self, img: QImage):
        self._frames += 1
        with self._frame_lock:
            self._latest = img
            pending, self._frame_pending = self._frame_pending, True
        if not pending:
            self.frame_ready.emit()

    def _on_frame(self, header: dict, payload: bytes):
        try:
            self.remote_width = int(header.get("width", 1920))
            self.remote_height = int(header.get("height", 1080))
            self.mon_left, self.mon_top = int(header.get("mon_left", 0)), int(header.get("mon_top", 0))
            self.monitors_count = int(header.get("monitors_count", 1))
            if header.get("codec") == "h264":
                img = self._decode_h264(header, payload)
            else:
                img = self._decode_jpeg(header, payload)
            if img is not None:
                self._publish(img)
            if "cx" in header:
                self.cursor_signal.emit(int(header["cx"]), int(header["cy"]), "baked")
        finally:
            if header.get("seq"):
                self.send({"type": "frame_ack", "seq": header["seq"]})

    def _decode_h264(self, header, payload):
        if self._decoder is None or header.get("key"):
            if not header.get("key"):
                self.send({"type": "request_keyframe"})
                return None
            self._decoder = av.CodecContext.create("h264", "r")
            self._decoder.thread_type = "SLICE"
            self._decoder.flags |= av.codec.context.Flags.low_delay
        try:
            frames = self._decoder.decode(av.Packet(payload))
        except av.FFmpegError:
            self._decoder = None
            self.send({"type": "request_keyframe"})
            return None
        if not frames:
            return None
        plane = frames[-1].reformat(format="bgra").planes[0]
        return QImage(bytes(plane), plane.width, plane.height, plane.line_size, QImage.Format.Format_RGB32).copy()

    def _decode_jpeg(self, header, payload):
        part = QImage.fromData(payload, "JPEG")
        if part.isNull():
            return None
        size = (int(header.get("scaled_w", part.width())), int(header.get("scaled_h", part.height())))
        if header.get("key", True):
            self._canvas = part.convertToFormat(QImage.Format.Format_RGB32)
        elif self._canvas is None or (self._canvas.width(), self._canvas.height()) != size:
            self.send({"type": "request_keyframe"})
            return None
        else:
            painter = QPainter(self._canvas)
            painter.drawImage(int(header.get("px", 0)), int(header.get("py", 0)), part)
            painter.end()
        return self._canvas.copy()

    def _process(self, header: dict, payload: bytes):
        kind = header.get("type", "")
        if kind == "frame":
            self._on_frame(header, payload)
        elif kind == "audio":
            if self._audio_on:
                if self._player is None:
                    self._player = AudioPlayer()
                self._player.push(payload)
        elif kind == "cursor":
            self.cursor_signal.emit(int(header.get("x", -1)), int(header.get("y", -1)), header.get("shape", "arrow"))
        elif kind == "stats":
            self.stats_signal.emit(header)
        elif kind == "pong":
            if not self.is_connected:
                self._on_connected(header)
        elif kind == "dir_listing":
            self.dir_listing_signal.emit(header)
        elif kind == "screen_file_grabbed":
            self.screen_file_grabbed_signal.emit(header)
        elif kind == "clipboard_data":
            self.clipboard_data_signal.emit(header)
        elif kind == "upload_complete":
            self.transfer_complete_signal.emit(
                header.get("transfer_id", ""), f"{header.get('filename', '')} → {self.hostname}")
        elif kind in ("download_start", "download_chunk", "download_finish"):
            self._v1_download_packet(kind, header, payload)
        elif kind == "error":
            self.error_signal.emit(f"{self.hostname}: {header.get('message', tr('неизвестная ошибка'))}")

    def _on_connected(self, info: dict):
        self.info = info
        self.features = frozenset(info.get("features") or ())
        self.hostname = info.get("hostname") or self.hostname
        self.is_connected = True
        self.send(dict(self._stream_message(), type="start_stream", codecs=["h264"], client_cursor=True, stats=True))
        if self._audio_on:
            self.send({"type": "audio", "on": True})
        self.send({"type": "list_dir", "path": ""})
        self.connected_signal.emit(info)
        self.state_signal.emit("")

    # ---------------------------------------------------------------- ввод

    def send_mouse(self, action: str, x: int, y: int, button: str = "left", delta: int = 0, hdelta: int = 0):
        msg = {"type": "mouse", "action": action, "x": int(x), "y": int(y), "button": button, "delta": int(delta)}
        if hdelta:
            msg["hdelta"] = int(hdelta)
        self.send(msg)

    def send_key(self, action: str = "press", key: str = "", text: str = "", combo=None, vk=None, scan=None,
                 extended: bool = False):
        msg = {"type": "key", "action": action}
        for name, value in (("combo", combo), ("key", key), ("text", text), ("vk", vk), ("scan", scan),
                            ("extended", extended)):
            if value not in (None, "", False):
                msg[name] = value
        self.send(msg)

    def release_all_modifiers(self):
        """Отпускает залипшие Shift, Ctrl, Alt, Win на удалённом ПК."""
        for vk in (0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C, 0x10, 0x11, 0x12):
            self.send_key(action="up", vk=vk)

    # ------------------------------------------------------- файлы и буфер

    def request_dir(self, path: str = ""):
        self.send({"type": "list_dir", "path": path})

    def create_folder(self, parent: str, name: str):
        self.send({"type": "mkdir", "parent": parent, "name": name})

    def delete_item(self, path: str):
        self.send({"type": "delete_item", "path": path})

    def open_item_on_remote(self, path: str):
        self.send({"type": "open_item", "path": path})

    def grab_file_at_screen_point(self, x: int, y: int):
        self.send({"type": "grab_screen_file", "x": int(x) + self.mon_left, "y": int(y) + self.mon_top,
                   "click_first": True, "req_id": uuid.uuid4().hex[:8]})

    def request_clipboard(self):
        self.send({"type": "clipboard_get", "req_id": ""})

    def send_clipboard_text(self, text: str):
        self.send({"type": "clipboard_set_text", "text": text})

    # --------------------------------------------- агенты версии 1.x

    def _v1_send(self, header: dict, payload: bytes = b"") -> bool:
        # Не копим гигабайты в очереди, если сеть медленнее диска
        while self.is_connected and self._out.qsize() > 32:
            time.sleep(0.005)
        return self.send(header, payload)

    def v1_upload(self, local_path, dest_dir=None, drop_x=None, drop_y=None):
        """Агент 1.x портит файлы, если слать их вперемешку, поэтому строго по одному."""
        with self._v1_upload_lock:
            self._v1_upload(local_path, dest_dir, drop_x, drop_y)

    def v1_relay(self, source_path: str, target: "PeerConnection", dest: dict):
        self._v1_request(source_path, {"mode": "relay", "target_peer": target, "dest_dir": dest.get("dest_dir"),
                                       "drop_x": dest.get("drop_x"), "drop_y": dest.get("drop_y")})

    def v1_download(self, source_path: str, local_dir: str, clipboard_batch_id: str = ""):
        self._v1_request(source_path, {"mode": "local", "local_dest_dir": local_dir,
                                       "clipboard_batch_id": clipboard_batch_id})

    def _v1_request(self, source_path, ctx):
        tid = uuid.uuid4().hex[:8]
        ctx["source_path"] = source_path
        with self._downloads_lock:
            self._downloads[tid] = ctx
        self.send({"type": "download_request", "path": source_path, "transfer_id": tid})

    def _v1_upload(
        self,
        local_path: str,
        dest_dir: Optional[str],
        drop_x: Optional[int],
        drop_y: Optional[int],
    ):
        p = Path(local_path)
        if not p.exists():
            self.error_signal.emit(tr("Локальный файл не найден: {0}").format(local_path))
            return

        transfer_id = uuid.uuid4().hex[:8]
        orig_name = p.name
        is_zip_dir = False
        temp_zip: Optional[Path] = None

        try:
            if p.is_dir():
                is_zip_dir = True
                fd, tmp_name = tempfile.mkstemp(suffix=".zip", prefix="quadesk_up_")
                os.close(fd)
                temp_zip = Path(tmp_name)
                with zipfile.ZipFile(temp_zip, "w", zipfile.ZIP_DEFLATED) as zf:
                    for root, _, files in os.walk(p):
                        for f in files:
                            full_f = Path(root) / f
                            rel_f = full_f.relative_to(p)
                            zf.write(full_f, arcname=str(rel_f))
                send_path = temp_zip
                send_filename = f"{p.name}.quadesk_dir.zip"
            else:
                send_path = p
                send_filename = p.name

            total_size = max(1, send_path.stat().st_size)
            desc = f"{orig_name} → {self.hostname}"

            self._v1_send(
                {
                    "type": "upload_start",
                    "transfer_id": transfer_id,
                    "filename": send_filename,
                    "orig_name": orig_name,
                    "is_zip_dir": is_zip_dir,
                    "dest_dir": dest_dir,
                    "drop_x": drop_x,
                    "drop_y": drop_y,
                    "total_size": total_size,
                }
            )

            sent = 0
            with open(send_path, "rb") as fp:
                while self.running:
                    chunk = fp.read(FILE_CHUNK_SIZE)
                    if not chunk:
                        break
                    sent += len(chunk)
                    if not self._v1_send(
                        {
                            "type": "upload_chunk",
                            "transfer_id": transfer_id,
                        },
                        payload=chunk,
                    ):
                        break
                    self.transfer_progress_signal.emit(transfer_id, desc, sent, total_size)

            self._v1_send(
                {
                    "type": "upload_finish",
                    "transfer_id": transfer_id,
                    "orig_name": orig_name,
                }
            )
        except Exception as e:
            self.error_signal.emit(tr("Ошибка отправки {0}: {1}").format(orig_name, e))
        finally:
            if temp_zip and temp_zip.exists():
                try:
                    temp_zip.unlink()
                except Exception:
                    pass

    def _v1_download_packet(self, msg_type: str, header: dict, payload: bytes):
        tid = header.get("transfer_id", "")
        with self._downloads_lock:
            ctx = self._downloads.get(tid)
        if not ctx:
            return

        mode = ctx.get("mode")

        if mode == "relay":
            target_peer: PeerConnection = ctx["target_peer"]
            if msg_type == "download_start":
                ctx["orig_name"] = header.get("orig_name", "file")
                ctx["total_size"] = max(1, int(header.get("total_size", 1)))
                target_peer._v1_send(
                    {
                        "type": "upload_start",
                        "transfer_id": tid,
                        "filename": header.get("filename", "file"),
                        "orig_name": ctx["orig_name"],
                        "is_zip_dir": bool(header.get("is_zip_dir", False)),
                        "dest_dir": ctx.get("dest_dir"),
                        "drop_x": ctx.get("drop_x"),
                        "drop_y": ctx.get("drop_y"),
                        "total_size": ctx["total_size"],
                    }
                )
            elif msg_type == "download_chunk":
                target_peer._v1_send(
                    {"type": "upload_chunk", "transfer_id": tid},
                    payload=payload,
                )
                sent = int(header.get("sent", 0))
                total = max(1, int(header.get("total", ctx.get("total_size", 1))))
                desc = f"{ctx.get('orig_name', tr('Файл'))}: {self.hostname} → {target_peer.hostname}"
                self.transfer_progress_signal.emit(tid, desc, sent, total)
            elif msg_type == "download_finish":
                target_peer._v1_send(
                    {
                        "type": "upload_finish",
                        "transfer_id": tid,
                        "orig_name": ctx.get("orig_name", ""),
                    }
                )
                with self._downloads_lock:
                    self._downloads.pop(tid, None)

        elif mode == "local":
            dest_dir = Path(ctx["local_dest_dir"])
            dest_dir.mkdir(parents=True, exist_ok=True)
            if msg_type == "download_start":
                fname = Path(header.get("filename", "downloaded_file")).name
                ctx["orig_name"] = header.get("orig_name", fname)
                ctx["is_zip_dir"] = bool(header.get("is_zip_dir", False))
                ctx["total_size"] = max(1, int(header.get("total_size", 1)))
                target_path = dest_dir / fname
                ctx["temp_path"] = target_path
                ctx["fp"] = open(target_path, "wb")
            elif msg_type == "download_chunk":
                fp = ctx.get("fp")
                if fp and payload:
                    fp.write(payload)
                sent = int(header.get("sent", 0))
                total = max(1, int(header.get("total", ctx.get("total_size", 1))))
                desc = tr("{0}: {1} → Этот ПК").format(ctx.get('orig_name', tr('Файл')), self.hostname)
                self.transfer_progress_signal.emit(tid, desc, sent, total)
            elif msg_type == "download_finish":
                fp = ctx.get("fp")
                if fp:
                    fp.close()
                saved_path: Optional[Path] = ctx.get("temp_path")
                if saved_path and saved_path.exists() and ctx.get("is_zip_dir"):
                    extract_dir = dest_dir / ctx["orig_name"]
                    extract_dir.mkdir(parents=True, exist_ok=True)
                    with zipfile.ZipFile(saved_path, "r") as zf:
                        zf.extractall(extract_dir)
                    saved_path.unlink(missing_ok=True)
                    saved_path = extract_dir
                with self._downloads_lock:
                    self._downloads.pop(tid, None)
                cb_batch = ctx.get("clipboard_batch_id", "")
                if cb_batch and saved_path and saved_path.exists():
                    self.clipboard_file_ready.emit(cb_batch, str(saved_path))
                else:
                    self.transfer_complete_signal.emit(
                        tid,
                        tr("Скачано с {0}: {1} → {2}").format(self.hostname, ctx.get('orig_name'), dest_dir),
                    )
