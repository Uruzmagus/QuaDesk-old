# -*- coding: utf-8 -*-
"""
Сервер агента QuaDesk (работает на управляемых ПК). Роли:
  solo - обычный режим без службы: одно приложение в трее делает всё;
  core - запущен службой от имени SYSTEM: экран (включая вход в Windows и UAC),
         ввод, мост, обновление. Файлы, буфер и команды передаёт агенту пользователя;
  user - агент вошедшего пользователя рядом со службой, слушает только 127.0.0.1.

Видео, звук и ввод идут по одному соединению, а каждая передача файла - по отдельному.
"""

from __future__ import annotations

import ctypes
import ipaddress
import os
import secrets
import shutil
import socket
import tempfile
import threading
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Callable, Optional

import mss
import psutil

from src.common.lang import tr
from src.client import audio, desktop, ops, video
from src.client.capture import CaptureHub
from src.common import auth
from src.common.config import (
    APP_VERSION,
    DEFAULT_PORT,
    FILE_CHUNK_SIZE,
    WEB_PORT,
    get_desktop_path,
    get_special_folders,
    load_agent_settings,
    save_agent_settings,
    user_agent_port,
)
from src.common.protocol import recv_packet, send_packet
from src.common.tailscale import get_local_tailscale_info, probe_agent
from src.common.transfer import finish_socket, tune_socket, unique_path
from src.common.win_shell import (
    get_clipboard_files,
    get_clipboard_text,
    get_selected_files_at_point,
    get_drop_target_folder_at_point,
    set_clipboard_files,
    set_clipboard_text,
)

# Per-Monitor DPI Awareness для точных координат экрана и мыши
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

# Это умеет только процесс вошедшего пользователя
USER_MESSAGES = frozenset((
    "list_dir", "mkdir", "delete_item", "open_item", "grab_screen_file", "upload_start", "upload_chunk",
    "upload_finish", "download_request", "clipboard_get", "clipboard_set_text",
))

# Таблица виртуальных кодов клавиш Windows (VK)
VK_MAP = {
    "backspace": 0x08,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "shift": 0x10,
    "ctrl": 0x11,
    "control": 0x11,
    "alt": 0x12,
    "pause": 0x13,
    "capslock": 0x14,
    "escape": 0x1B,
    "esc": 0x1B,
    "space": 0x20,
    "pageup": 0x21,
    "pagedown": 0x22,
    "end": 0x23,
    "home": 0x24,
    "left": 0x25,
    "up": 0x26,
    "right": 0x27,
    "down": 0x28,
    "insert": 0x2D,
    "delete": 0x2E,
    "win": 0x5B,
    "super": 0x5B,
    "f1": 0x70,
    "f2": 0x71,
    "f3": 0x72,
    "f4": 0x73,
    "f5": 0x74,
    "f6": 0x75,
    "f7": 0x76,
    "f8": 0x77,
    "f9": 0x78,
    "f10": 0x79,
    "f11": 0x7A,
    "f12": 0x7B,
}


class ClientSession:
    """Одно подключение: Центр Управления, телефон или разовая операция."""

    def __init__(self, sock, addr, server: "QuaDeskAgentServer"):
        self.sock = sock
        self.addr = addr
        self.server = server
        self.send_lock = threading.Lock()
        self.running = True
        self.interactive = False  # True, если это просмотр экрана
        self.nonce = secrets.token_hex(16)
        # Права: "" - до входа, "offer" - только приём файла, "all". Агент пользователя слушает лишь этот ПК
        self.rights = "" if server.role != "user" and server.gate.required() else "all"
        self.from_web = False
        self._refused = False
        self._ticket_dest: dict = {}

        self.streaming = False
        self.fps = 14
        self.quality = 68
        self.max_width = 1280
        self.monitor_index = 1
        self.codec = "jpeg"
        self.client_cursor = False
        self.mon_left = self.mon_top = 0
        self.monitors_count = 1

        # Подтверждения кадров: не даём очереди копиться в сети
        self._ack_cond = threading.Condition()
        self._sent_at: dict = {}
        self._seq = 0
        self._force_key = True
        self._rtt = 0.05
        self._rtt_min = 1.0
        self._scale = 1.0  # доля от целевого битрейта

        self._follower = desktop.DesktopFollower(server.role == "core")
        self._user_link = None
        self._user_lock = threading.Lock()
        self._uploads: dict = {}

    # -------------------------------------------------------------- основа

    def send(self, header: dict, payload: bytes = b"") -> bool:
        if not self.running:
            return False
        if send_packet(self.sock, header, payload, lock=self.send_lock):
            return True
        self.running = False
        return False

    def start(self):
        threading.Thread(target=self._read_loop, daemon=True).start()

    def stop(self):
        was_running, self.running = self.running, False
        self.streaming = False
        with self._ack_cond:
            self._ack_cond.notify_all()
        self.server.audio.remove(self)
        if self.interactive and was_running and self.server.role != "user":
            desktop.release_modifiers()
        for up in list(self._uploads.values()):
            up["fp"].close()
            up["part"].unlink(missing_ok=True)
        self._uploads.clear()
        link, self._user_link = self._user_link, None
        for s in (link, self.sock):
            if s is not None:
                try:
                    s.close()
                except OSError:
                    pass

    def _read_loop(self):
        try:
            while self.running:
                if not self.rights:
                    self.sock.settimeout(30)
                pkt = recv_packet(self.sock, 0 if self.rights else 65536)
                if pkt is None:
                    break
                header, payload = pkt
                kind = header.get("type", "")
                if self.rights != "all" and not self._allowed(kind, header):
                    continue
                if kind == "bridge_connect":
                    self._run_tcp_bridge(header)
                    break
                if kind in ops.ONE_SHOT:
                    self._run_one_shot(kind, header)
                    break
                try:
                    self._handle_packet(kind, header, payload)
                except Exception as e:
                    self.server.log(tr("Ошибка обработки %s: %s") % (kind, e))
        finally:
            if self.running:
                finish_socket(self.sock)
            self.stop()
            self.server.on_session_closed(self)

    def _allowed(self, kind: str, header: dict) -> bool:
        """До входа доступны только проверка связи и сам вход."""
        if kind in ("auth", "auth_plain") and not self.rights:
            if kind == "auth_plain" and not self.from_web:
                return False
            nonce, self.nonce = self.nonce, secrets.token_hex(16)
            self.rights, reply = self.server.gate.check(header, nonce, self.addr[0])
            if self.rights:
                self.sock.settimeout(None)
            if self.rights == "offer":
                self._ticket_dest = self.server.gate.ticket_dest(str(header["ticket"]))
            self.send(reply)
            return False
        if kind in ("ping", "hb"):
            return True
        if kind == "offer" == self.rights:
            # Куда положить файл, решил Центр, а не тот, кто его присылает
            for name in auth.DEST_FIELDS:
                header.pop(name, None)
            header.update(self._ticket_dest)
            return True
        # Окну в трее этого же ПК для состояния и журнала пароль не нужен
        if kind == "subscribe_status" and self.addr[0] == "127.0.0.1" and not self.from_web:
            self.sock.settimeout(None)
            self.rights = "status"
            self.server.add_status_listener(self)
            return False
        if not self._refused:
            self._refused = True
            self.send({"type": "error", "code": "auth", "message": tr("Этот ПК требует пароль")})
        return False

    def _run_one_shot(self, kind: str, header: dict):
        if kind in ("exec", "update") and self.server.role != "user" and not ops.is_admin_origin(
                self.addr[0], self.server.setting("admin_from_lan")):
            self.send({"type": "error", "message":
                       tr("На этом ПК команды и обновления разрешены только через Tailscale. Включите в агенте "
                       "галочку «Разрешить команды и обновления из локальной сети».")})
            return
        if kind in ops.USER_OPS and self.server.role == "core":
            self._proxy_to_user(header)
        else:
            ops.run_op(self.server, self.sock, header)

    # --------------------------------------------- связь с агентом пользователя

    def _connect_user_agent(self):
        sock = socket.create_connection(("127.0.0.1", user_agent_port()), timeout=2)
        tune_socket(sock)
        sock.settimeout(None)
        return sock

    def _proxy_to_user(self, first: dict):
        try:
            other = self._connect_user_agent()
        except OSError:
            self.send({"type": "error", "message": tr("На этом ПК никто не вошёл в Windows: файлы и команды недоступны")})
            return
        try:
            if send_packet(other, first):
                self._pump_both(self.sock, other)
        finally:
            other.close()

    def _forward_to_user(self, header: dict, payload: bytes):
        with self._user_lock:
            for _ in range(2):
                if self._user_link is None:
                    try:
                        self._user_link = self._connect_user_agent()
                    except OSError:
                        break
                    threading.Thread(target=self._user_reader, args=(self._user_link,), daemon=True).start()
                if send_packet(self._user_link, header, payload):
                    return
                self._user_link = None
        if header["type"] != "list_dir":
            self.send({"type": "error", "message": tr("На этом ПК никто не вошёл в Windows")})

    def _user_reader(self, link):
        while self.running:
            pkt = recv_packet(link)
            if pkt is None or not self.send(*pkt):
                break
        with self._user_lock:
            if self._user_link is link:
                self._user_link = None
        link.close()

    # -------------------------------------------------------- экран и звук

    def on_frame_ack(self, seq: int):
        now = time.perf_counter()
        with self._ack_cond:
            sent = self._sent_at.pop(seq, None)
            for old in [s for s in self._sent_at if s < seq]:
                del self._sent_at[old]
            self._ack_cond.notify_all()
        if sent is not None:
            rtt = now - sent
            self._rtt = self._rtt * 0.8 + rtt * 0.2
            # Минимум медленно растёт, чтобы забыть старый маршрут
            self._rtt_min = min(rtt, self._rtt_min * 1.002)

    def _wait_slot(self) -> bool:
        """Ждёт, пока зритель подтвердит предыдущие кадры."""
        window = min(12, max(2, int(self._rtt_min * self.fps) + 2))
        with self._ack_cond:
            if not self._ack_cond.wait_for(
                    lambda: not (self.running and self.streaming) or len(self._sent_at) < window, 3.0):
                self._sent_at.clear()
                self._force_key = True
        return self.running and self.streaming

    def _adapt(self) -> bool:
        """Подстраивает битрейт под канал. True - значение заметно изменилось."""
        lag = self._rtt - self._rtt_min
        old = self._scale
        if lag > 0.12:
            self._scale = max(0.08, self._scale * 0.65)
        elif lag < 0.04 and self._scale < 1.0:
            self._scale = min(1.0, self._scale * 1.25)
        return abs(old - self._scale) > 0.001

    def _target_bitrate(self, w: int, h: int) -> int:
        if self.max_width and w > self.max_width:
            w, h = self.max_width, h * self.max_width // w
        bits = 0.02 + (max(30, min(95, self.quality)) - 30) / 65.0 * 0.10
        return max(400_000, int(w * h * self.fps * bits * self._scale))

    def _stream_loop(self):
        encoder = None
        jpeg = video.JpegEncoder()
        source = None
        last_seq = 0
        refine = 0
        next_adapt = time.perf_counter() + 1.5
        last_key = 0.0
        try:
            while self.running and self.streaming:
                t0 = time.perf_counter()
                if source is None or source.index != self.monitor_index:
                    if source is not None:
                        self.server.capture.release(source)
                    source = self.server.capture.acquire(self.monitor_index)
                    last_seq = 0
                    self._force_key = True
                if not self._wait_slot():
                    break
                # Кадр берём после ожидания, чтобы он был самым свежим
                want_key = self._force_key
                frame = None if want_key else source.wait_frame(last_seq, 0.08)
                if frame is None:
                    if want_key and source.latest() is None:
                        source.wait_frame(0, 0.5)
                    if want_key or refine > 0:
                        # Экран замер: пара повторных кадров доводит текст до полной чёткости
                        frame = source.latest()
                        refine -= 1
                    if frame is None:
                        continue
                else:
                    refine = 3
                last_seq = frame.seq
                mon = source.mon
                self.mon_left, self.mon_top = mon["left"], mon["top"]
                self.monitors_count = source.count
                header = {
                    "type": "frame", "width": frame.width, "height": frame.height,
                    "mon_left": mon["left"], "mon_top": mon["top"],
                    "monitors_count": source.count, "monitor_index": min(self.monitor_index, source.count),
                }
                self._force_key = False
                if self.codec == "h264":
                    now = time.perf_counter()
                    if now >= next_adapt:
                        next_adapt = now + 1.5
                        if self._adapt():
                            encoder = None
                    wanted = (frame.width, frame.height, self.max_width, self.fps, self.quality)
                    if encoder is None or encoder[1] != wanted:
                        encoder = (video.H264Encoder(frame.width, frame.height, self.max_width, self.fps,
                                                     self._target_bitrate(frame.width, frame.height)), wanted)
                        want_key = True
                    data, is_key = encoder[0].encode(frame, int(t0 * 1000), want_key)
                    if not data:
                        continue
                    header.update(codec="h264", key=is_key, scaled_w=encoder[0].width, scaled_h=encoder[0].height)
                else:
                    if t0 >= next_adapt:
                        next_adapt = t0 + 1.0
                        self._adapt()
                    cursor = None
                    if not self.client_cursor:
                        pos = desktop.get_cursor()
                        if pos:
                            cursor = (pos[0] - mon["left"], pos[1] - mon["top"])
                    if t0 - last_key > 10:
                        want_key = True
                    result = jpeg.encode(frame, self.max_width, max(30, self.quality * max(0.5, self._scale)),
                                         want_key, cursor)
                    if result is None:
                        time.sleep(0.02)
                        continue
                    data, px, py, sw, sh, is_key = result
                    if is_key:
                        last_key = t0
                    header.update(key=is_key, px=px, py=py, scaled_w=sw, scaled_h=sh)
                    if cursor:
                        header.update(cx=cursor[0], cy=cursor[1])
                self._seq += 1
                header["seq"] = self._seq
                with self._ack_cond:
                    self._sent_at[self._seq] = time.perf_counter()
                if not self.send(header, data):
                    break
                rest = 1.0 / max(1, min(60, self.fps)) - (time.perf_counter() - t0) - 0.001
                if rest > 0:
                    time.sleep(rest)
        except Exception as e:
            self.server.log(tr("Ошибка трансляции: %s") % e)
            if self.codec == "h264" and self.running and self.streaming:
                self.codec = "jpeg"
                self._force_key = True
                threading.Thread(target=self._stream_loop, daemon=True).start()
        finally:
            if source is not None:
                self.server.capture.release(source)

    def _cursor_loop(self):
        """Курсор идёт отдельно от картинки, поэтому не зависит от частоты кадров."""
        follower = desktop.DesktopFollower(self.server.role == "core")
        last = None
        tick = 0
        while self.running and self.streaming:
            if tick % 15 == 0:
                follower.follow()
            tick += 1
            cur = desktop.get_cursor()
            if cur and cur != last:
                last = cur
                self.send({"type": "cursor", "x": cur[0] - self.mon_left, "y": cur[1] - self.mon_top,
                           "shape": cur[2]})
            time.sleep(1 / 60.0)

    def _stats_loop(self):
        while self.running:
            self.send(dict(self.server.stats(), type="stats", rtt=round(self._rtt * 1000)))
            time.sleep(2)

    # ------------------------------------------------------------- команды

    def _handle_packet(self, msg_type: str, header: dict, payload: bytes):
        if msg_type == "ping":
            info = self.server.describe()
            if self.rights != "all":
                for name in ("macs", "special_folders"):
                    info.pop(name, None)
                if not self.rights:
                    info["auth"] = self.server.gate.challenge(self.nonce)
            self.send(info)
        elif msg_type == "ticket":
            self.send({"type": "ticket", "ticket": self.server.gate.new_ticket(header.get("dest") or {})})
        elif msg_type == "hb":
            self.send({"type": "hb"})
        elif msg_type == "frame_ack":
            self.on_frame_ack(int(header.get("seq", 0)))
        elif msg_type == "mouse":
            if self.server.allow_control:
                self._handle_mouse(header)
        elif msg_type == "key":
            if self.server.allow_control:
                self._handle_key(header)
        elif msg_type in ("start_stream", "update_stream"):
            self._configure_stream(header, msg_type == "start_stream")
        elif msg_type == "request_keyframe":
            self._force_key = True
        elif msg_type == "stop_stream":
            self.streaming = False
        elif msg_type == "audio":
            if header.get("on"):
                ok = self.server.audio.add(self, lambda data: self.send({"type": "audio"}, data))
                if not ok:
                    self.send({"type": "error", "message": tr("На этом ПК передача звука не поддерживается")})
            else:
                self.server.audio.remove(self)
        elif msg_type == "wol":
            count = ops.send_wol(str(header.get("mac", "")))
            self.send({"type": "wol_sent", "networks": count})
        elif msg_type == "bridge_scan":
            threading.Thread(target=self._handle_bridge_scan,
                             args=(int(header.get("target_port") or self.server.port),), daemon=True).start()
        elif msg_type == "subscribe_status":
            if self.addr[0] == "127.0.0.1":
                self.server.add_status_listener(self)
        elif msg_type in USER_MESSAGES:
            if self.server.role == "core":
                self._forward_to_user(header, payload)
            else:
                self._handle_user_message(msg_type, header, payload)

    def _configure_stream(self, header: dict, start: bool):
        before = (self.fps, self.quality, self.max_width, self.monitor_index)
        self.fps = max(1, min(60, int(header.get("fps", self.fps))))
        self.quality = max(20, min(95, int(header.get("quality", self.quality))))
        self.max_width = max(0, int(header.get("max_width", self.max_width)))
        self.monitor_index = max(1, int(header.get("monitor_index", self.monitor_index)))
        if start or before != (self.fps, self.quality, self.max_width, self.monitor_index):
            self._force_key = True
        if not start or self.streaming:
            return
        self.interactive = True
        self.client_cursor = bool(header.get("client_cursor"))
        self.codec = "h264" if "h264" in (header.get("codecs") or []) and video.pick_encoder() else "jpeg"
        self.streaming = True
        threading.Thread(target=self._stream_loop, daemon=True).start()
        if self.client_cursor:
            threading.Thread(target=self._cursor_loop, daemon=True).start()
        if header.get("stats"):
            threading.Thread(target=self._stats_loop, daemon=True).start()
        self.server.log(tr("Просмотр экрана: %s (%s)") % (self.addr[0], self.codec.upper()))
        self.server.notify_status()

    def _handle_mouse(self, header: dict):
        self._follower.follow()
        x = int(header.get("x", 0)) + self.mon_left
        y = int(header.get("y", 0)) + self.mon_top
        action = header.get("action", "move")
        button = header.get("button", "left")
        if action in ("down", "up"):
            desktop.send_mouse(x, y, button, action == "down")
        elif action == "wheel":
            desktop.send_mouse(x, y, wheel=int(header.get("delta", 0)), hwheel=int(header.get("hdelta", 0)))
        elif action in ("click", "dblclick"):
            for _ in range(2 if action == "dblclick" else 1):
                desktop.send_mouse(x, y, button, True)
                time.sleep(0.015)
                desktop.send_mouse(x, y, button, False)
                time.sleep(0.015)
        else:
            desktop.send_mouse(x, y)

    def _handle_key(self, header: dict):
        self._follower.follow()
        action = header.get("action", "press")
        combo = header.get("combo")
        if isinstance(combo, list) and combo:
            names = [str(k).lower() for k in combo]
            if sorted(names) == ["alt", "ctrl", "delete"]:
                if not desktop.request_sas():
                    self.send({"type": "error", "message":
                               tr("Ctrl+Alt+Del работает, когда агент установлен как служба")})
                return
            vks = [v for v in (VK_MAP.get(n) or (ord(n.upper()) if len(n) == 1 else 0) for n in names) if v]
            # Модификаторы, которые пользователь уже держит, не трогаем
            vks = [v for v in vks if not (v in (0x10, 0x11, 0x12) and desktop.is_down(v))]
            for vk in vks:
                desktop.send_vk(vk, True)
            time.sleep(0.02)
            for vk in reversed(vks):
                desktop.send_vk(vk, False)
            return
        if header.get("vk") is not None:
            desktop.send_vk(int(header["vk"]), action != "up", int(header.get("scan", 0)),
                            bool(header.get("extended")))
            return
        name = str(header.get("key", "")).lower()
        if name in VK_MAP:
            if action in ("down", "press"):
                desktop.send_vk(VK_MAP[name], True)
            if action in ("up", "press"):
                desktop.send_vk(VK_MAP[name], False)
            return
        text = header.get("text", "")
        if text and action != "up":
            desktop.send_text(str(text))

    # --------------------------------------- файлы, буфер (права пользователя)

    def _handle_user_message(self, msg_type: str, header: dict, payload: bytes):
        if msg_type == "list_dir":
            self._handle_list_dir(header.get("path") or str(get_desktop_path()))
        elif msg_type == "mkdir":
            parent = header.get("parent") or str(get_desktop_path())
            try:
                (Path(parent) / header.get("name", tr("Новая папка"))).mkdir(parents=True, exist_ok=True)
                self._handle_list_dir(parent)
            except OSError as e:
                self.send({"type": "error", "message": tr("Ошибка создания папки: %s") % e})
        elif msg_type == "delete_item":
            target = Path(header.get("path", ""))
            try:
                if target.is_dir():
                    shutil.rmtree(str(target))
                elif target.exists():
                    target.unlink()
                self.server.log(tr("Удалено: %s") % target)
                self._handle_list_dir(str(target.parent))
            except OSError as e:
                self.send({"type": "error", "message": tr("Ошибка удаления: %s") % e})
        elif msg_type == "open_item":
            try:
                os.startfile(header.get("path", ""))
            except OSError as e:
                self.send({"type": "error", "message": tr("Не удалось открыть: %s") % e})
        elif msg_type == "grab_screen_file":
            threading.Thread(target=self._handle_grab_screen_file, daemon=True, args=(
                int(header.get("x", 0)), int(header.get("y", 0)),
                bool(header.get("click_first", True)), header.get("req_id", ""))).start()
        elif msg_type == "upload_start":
            self._handle_upload_start(header)
        elif msg_type == "upload_chunk":
            self._handle_upload_chunk(header, payload)
        elif msg_type == "upload_finish":
            self._handle_upload_finish(header)
        elif msg_type == "download_request":
            threading.Thread(target=self._handle_download_request, daemon=True,
                             args=(header.get("path", ""), header.get("transfer_id", ""))).start()
        elif msg_type == "clipboard_get":
            files = get_clipboard_files()
            infos = []
            for name in files:
                p = Path(name)
                infos.append({"path": str(p), "name": p.name, "is_dir": p.is_dir(),
                              "size": p.stat().st_size if p.is_file() else 0})
            self.send({"type": "clipboard_data", "files": infos, "text": "" if files else get_clipboard_text(),
                       "req_id": header.get("req_id", "")})
        elif msg_type == "clipboard_set_text":
            set_clipboard_text(header.get("text", ""))

    def _handle_list_dir(self, req_path: str):
        p = Path(req_path)
        if not p.exists() or not p.is_dir():
            p = get_desktop_path()

        entries = []
        try:
            for item in p.iterdir():
                try:
                    st = item.stat()
                    entries.append(
                        {
                            "name": item.name,
                            "path": str(item),
                            "is_dir": item.is_dir(),
                            "size": 0 if item.is_dir() else st.st_size,
                            "mtime": int(st.st_mtime),
                        }
                    )
                except PermissionError:
                    continue
                except Exception:
                    continue
        except Exception as e:
            self.send({"type": "error", "message": tr("Ошибка чтения папки: {0}").format(e)})
            return

        entries.sort(key=lambda x: (not x["is_dir"], x["name"].lower()))
        self.send(
            {
                "type": "dir_listing",
                "path": str(p),
                "parent": str(p.parent) if p.parent != p else str(p),
                "entries": entries,
                "special_folders": get_special_folders(),
            }
        )

    def _handle_grab_screen_file(self, x: int, y: int, click_first: bool, req_id: str):
        files = get_selected_files_at_point(x, y, click_first=click_first)
        items = []
        for fp in files:
            try:
                p = Path(fp)
                if p.exists():
                    items.append(
                        {
                            "path": str(p),
                            "name": p.name,
                            "is_dir": p.is_dir(),
                            "size": p.stat().st_size if p.is_file() else 0,
                        }
                    )
            except Exception:
                pass
        if items:
            self.server.log(tr("Захвачен файл с экрана ({0}, {1}): {2}").format(x, y, items[0]['name']))
        self.send(
            {
                "type": "screen_file_grabbed",
                "req_id": req_id,
                "items": items,
                "x": x,
                "y": y,
            }
        )

    # Старый формат передачи: им пользуется Центр версии 1.x.
    # Раньше все файлы писались в один открытый файл и портили друг друга,
    # теперь у каждой передачи своё состояние.

    def _handle_upload_start(self, header: dict):
        tid = str(header.get("transfer_id", ""))
        name = Path(header.get("filename", "received_file")).name
        dest = header.get("dest_dir")
        if not dest and header.get("drop_x") is not None and header.get("drop_y") is not None:
            dest = get_drop_target_folder_at_point(int(header["drop_x"]), int(header["drop_y"]))
        folder = Path(dest) if dest else Path(self.server.incoming_dir)
        if not folder.is_dir():
            folder = get_desktop_path()
        part = folder / ("%s.%s.tgpart" % (name, "".join(c for c in tid if c.isalnum()) or "v1"))
        try:
            self._uploads[tid] = {
                "fp": open(part, "wb"), "part": part, "dest": folder, "name": name, "failed": "",
                "orig": Path(header.get("orig_name") or name).name, "zip": bool(header.get("is_zip_dir")),
            }
        except OSError as e:
            self.send({"type": "error", "message": tr("Ошибка создания файла %s: %s") % (part, e)})

    def _handle_upload_chunk(self, header: dict, payload: bytes):
        up = self._uploads.get(str(header.get("transfer_id", "")))
        if up and payload and not up["failed"]:
            try:
                up["fp"].write(payload)
            except OSError as e:
                up["failed"] = str(e)

    def _handle_upload_finish(self, header: dict):
        tid = str(header.get("transfer_id", ""))
        up = self._uploads.pop(tid, None)
        if not up:
            return
        up["fp"].close()
        try:
            if up["failed"]:
                raise OSError(up["failed"])
            if up["zip"]:
                final = unique_path(up["dest"] / up["orig"])
                with zipfile.ZipFile(str(up["part"])) as zf:
                    zf.extractall(str(final))
                up["part"].unlink()
            else:
                final = unique_path(up["dest"] / up["name"])
                os.rename(str(up["part"]), str(final))
        except (OSError, zipfile.BadZipFile) as e:
            if up["part"].exists():
                up["part"].unlink()
            self.send({"type": "error", "message": tr("Файл %s не сохранён: %s") % (up["orig"], e)})
            return
        if self.server.auto_clipboard_on_receive:
            set_clipboard_files([str(final)])
        self.server.log(tr("Получено: %s") % final)
        self.send({"type": "upload_complete", "transfer_id": tid, "saved_path": str(final),
                   "folder": str(final.parent), "filename": final.name})
        self._handle_list_dir(str(final.parent))

    def _handle_download_request(self, file_path: str, transfer_id: str):
        p = Path(file_path)
        if not p.exists():
            self.send({"type": "error", "message": tr("Файл не найден: {0}").format(file_path), "transfer_id": transfer_id})
            return

        temp_zip: Optional[Path] = None
        is_zip_dir = False
        orig_name = p.name

        try:
            if p.is_dir():
                is_zip_dir = True
                fd, tmp_name = tempfile.mkstemp(suffix=".zip", prefix="quadesk_dir_")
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

            total_size = send_path.stat().st_size
            self.server.log(tr("Отправка '{0}' ({1} КБ)...").format(orig_name, total_size // 1024))

            self.send(
                {
                    "type": "download_start",
                    "transfer_id": transfer_id,
                    "filename": send_filename,
                    "orig_name": orig_name,
                    "is_zip_dir": is_zip_dir,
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
                    if not self.send(
                        {
                            "type": "download_chunk",
                            "transfer_id": transfer_id,
                            "sent": sent,
                            "total": total_size,
                        },
                        payload=chunk,
                    ):
                        break

            self.send(
                {
                    "type": "download_finish",
                    "transfer_id": transfer_id,
                    "orig_name": orig_name,
                    "is_zip_dir": is_zip_dir,
                    "total_size": total_size,
                }
            )
            self.server.log(tr("Отправка '{0}' завершена").format(orig_name))
        except Exception as e:
            self.send({"type": "error", "message": tr("Ошибка отправки файла: {0}").format(e), "transfer_id": transfer_id})
        finally:
            if temp_zip and temp_zip.exists():
                try:
                    temp_zip.unlink()
                except Exception:
                    pass

    @staticmethod
    def _get_local_lan_candidates() -> tuple[list[str], list[str]]:
        """Возвращает (список_подсетей, список_IP_кандидатов) в локальных частных сетях ПК."""
        tailscale_net = ipaddress.IPv4Network("100.64.0.0/10")
        try:
            stats = psutil.net_if_stats()
        except Exception:
            stats = {}

        own_ips: set[str] = set()
        subnets: list[ipaddress.IPv4Network] = []
        seen_subnets: set[str] = set()

        for iface_name, addrs in psutil.net_if_addrs().items():
            if iface_name in stats and not stats[iface_name].isup:
                continue
            low_name = iface_name.lower()
            is_ts_iface = "tailscale" in low_name
            for addr in addrs:
                if addr.family != socket.AF_INET:
                    continue
                ip_str = addr.address
                try:
                    ip_obj = ipaddress.IPv4Address(ip_str)
                except Exception:
                    continue
                own_ips.add(ip_str)
                if (
                    ip_obj.is_loopback
                    or ip_obj.is_link_local
                    or ip_obj in tailscale_net
                    or is_ts_iface
                    or not ip_obj.is_private
                ):
                    continue

                # Ограничиваем сканирование максимум /24 подсетью, чтобы поиск занимал 1-3 сек.
                net: Optional[ipaddress.IPv4Network] = None
                if addr.netmask:
                    try:
                        parsed = ipaddress.IPv4Network(f"{ip_str}/{addr.netmask}", strict=False)
                        if parsed.prefixlen >= 24:
                            net = parsed
                    except Exception:
                        pass
                if net is None:
                    net = ipaddress.IPv4Network(f"{ip_str}/24", strict=False)

                net_key = str(net)
                if net_key not in seen_subnets:
                    seen_subnets.add(net_key)
                    subnets.append(net)

        candidates: list[str] = []
        seen_candidates: set[str] = set()
        for net in subnets:
            for host in net.hosts():
                host_str = str(host)
                if host_str in own_ips or host_str in seen_candidates:
                    continue
                seen_candidates.add(host_str)
                candidates.append(host_str)
                if len(candidates) >= 1024:
                    break
            if len(candidates) >= 1024:
                break

        return [str(s) for s in subnets], candidates

    def _handle_bridge_scan(self, target_port: Optional[int] = None):
        scan_port = target_port or self.server.port
        subnets, candidates = self._get_local_lan_candidates()
        self.server.log(
            tr("Поиск QuaDesk-клиентов в локальной сети моста ({0})...").format(', '.join(subnets) or tr('нет подсетей'))
        )
        found: list[dict] = []
        if candidates:
            with ThreadPoolExecutor(max_workers=64) as pool:
                future_map = {
                    pool.submit(probe_agent, ip, scan_port, 0.45): ip for ip in candidates
                }
                for fut in as_completed(future_map):
                    ip = future_map[fut]
                    try:
                        info = fut.result()
                    except Exception:
                        info = None
                    if info:
                        found.append(
                            {
                                "ip": ip,
                                "hostname": info.get("hostname", ip),
                                "width": int(info.get("width", 1920)),
                                "height": int(info.get("height", 1080)),
                            }
                        )

        found.sort(
            key=lambda x: tuple(int(p) for p in x["ip"].split("."))
            if x["ip"].count(".") == 3
            else (0,)
        )
        self.server.log(tr("Мост обнаружил клиентов в локальной сети: {0}").format(len(found)))
        self.send(
            {
                "type": "bridge_scan_result",
                "hosts": found,
                "subnets": subnets,
            }
        )

    def _run_tcp_bridge(self, header: dict):
        """Переводит соединение в прозрачный TCP-мост до target_ip:target_port в локальной сети."""
        target_ip = str(header.get("target_ip", "")).strip()
        target_port = int(header.get("target_port") or DEFAULT_PORT)
        self.streaming = False

        if not target_ip:
            self.send({"type": "error", "message": tr("Не указан target_ip для подключения через мост.")})
            return

        target_sock: Optional[socket.socket] = None
        try:
            target_sock = socket.create_connection((target_ip, target_port), timeout=4.0)
            target_sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            target_sock.settimeout(None)
        except Exception as e:
            self.send(
                {
                    "type": "error",
                    "message": tr("Мост ({0}) не смог подключиться к {1}:{2}: {3}").format(self.server.hostname, target_ip, target_port, e),
                }
            )
            return

        if not self.send({"type": "bridge_ready", "target_ip": target_ip, "target_port": target_port}):
            try:
                target_sock.close()
            except Exception:
                pass
            return

        self.server.log(tr("Мост открыт: {0} -> {1}:{2}").format(self.addr[0], target_ip, target_port))
        try:
            self.sock.settimeout(None)
        except Exception:
            pass

        self._pump_both(self.sock, target_sock)

        try:
            target_sock.close()
        except Exception:
            pass
        self.server.log(tr("Мост закрыт: {0} -> {1}:{2}").format(self.addr[0], target_ip, target_port))

    @staticmethod
    def _pump_both(a, b):
        """Соединяет два сокета, пока один из них не закроется."""
        def force():
            for s in (a, b):
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

        # Одна сторона закончила: вторая должна успеть дочитать хвост
        limit = threading.Timer(15, force)
        limit.daemon = True

        def pump(src, dst):
            try:
                while True:
                    data = src.recv(262144)
                    if not data:
                        break
                    dst.sendall(data)
                dst.shutdown(socket.SHUT_WR)
                with lock:
                    if limit.ident is None:
                        limit.start()
            except OSError:
                force()

        lock = threading.Lock()
        a.settimeout(None)
        b.settimeout(None)
        other = threading.Thread(target=pump, args=(b, a), daemon=True)
        other.start()
        pump(a, b)
        other.join()
        limit.cancel()


class QuaDeskAgentServer:
    """TCP-сервер агента."""

    def __init__(self, port: int = DEFAULT_PORT, log_callback: Optional[Callable[[str], None]] = None,
                 status_callback: Optional[Callable[[int], None]] = None, role: str = "solo"):
        self.role = role
        self.port = user_agent_port() if role == "user" else port
        self.log_callback = log_callback
        self.status_callback = status_callback
        self.hostname, self.tailscale_ip = get_local_tailscale_info()
        self._settings: dict = {}
        self._settings_until = 0.0
        self._server_sock = None
        self._running = False
        self.sessions: list = []
        self._lock = threading.Lock()
        self._listeners: list = []
        self._cpu = 0.0
        self.capture = CaptureHub(role == "core", self.log)
        self.audio = audio.AudioHub(self.log)
        self.web = None
        self.gate = auth.Gate(self.log)

    # Настройки общие для службы и окна в трее, поэтому читаем их из файла
    def setting(self, name: str):
        now = time.monotonic()
        if now >= self._settings_until:
            self._settings = load_agent_settings()
            self._settings_until = now + 1.0
        return self._settings[name]

    def set_setting(self, name: str, value) -> bool:
        ok = save_agent_settings(**{name: value})
        self._settings_until = 0.0
        if not ok:
            self.log(tr("Не удалось сохранить настройку: нет прав на запись"))
        return ok

    @property
    def allow_control(self) -> bool:
        return bool(self.setting("allow_control"))

    @allow_control.setter
    def allow_control(self, value: bool):
        self.set_setting("allow_control", bool(value))

    @property
    def auto_clipboard_on_receive(self) -> bool:
        return bool(self.setting("auto_clipboard_on_receive"))

    @auto_clipboard_on_receive.setter
    def auto_clipboard_on_receive(self, value: bool):
        self.set_setting("auto_clipboard_on_receive", bool(value))

    @property
    def incoming_dir(self) -> str:
        return self.setting("incoming_dir") or str(get_desktop_path())

    @incoming_dir.setter
    def incoming_dir(self, value: str):
        self.set_setting("incoming_dir", str(value))

    def log(self, msg: str):
        line = "[%s] %s" % (time.strftime("%H:%M:%S"), msg)
        if self.log_callback:
            try:
                self.log_callback(line)
            except Exception:
                pass
        for s in list(self._listeners):
            if not s.send({"type": "log", "line": line}):
                self._drop_listener(s)

    def describe(self) -> dict:
        w, h, count = self.get_screen_geometry()
        features = ["files2", "exec", "update", "wol", "hb", "stats", "cursor"]
        if video.HAVE_H264:
            features.append("h264")
        if audio.HAVE_AUDIO:
            features.append("audio")
        if self.role == "core":
            features.append("service")
        if self.gate.required():
            features.append("password")
        return {
            "type": "pong", "product": "quadesk", "hostname": self.hostname, "ip": self.tailscale_ip, "width": w, "height": h,
            "monitors_count": count, "supports_bridge": True, "version": APP_VERSION, "features": features,
            "flavor": ops.package_flavor(), "macs": ops.local_macs(),
            "special_folders": {} if self.role == "core" else get_special_folders(),
        }

    def stats(self) -> dict:
        mem = psutil.virtual_memory()
        try:
            disk = psutil.disk_usage(os.environ.get("SystemDrive", "C:") + "\\")
            free, total = disk.free, disk.total
        except OSError:
            free = total = 0
        return {"cpu": self._cpu, "mem": mem.percent, "disk_free": free, "disk_total": total}

    def get_screen_geometry(self):
        try:
            with mss.mss() as sct:
                monitors = sct.monitors
                mon = monitors[1] if len(monitors) > 1 else monitors[0]
                return int(mon["width"]), int(mon["height"]), max(1, len(monitors) - 1)
        except Exception:
            return 1920, 1080, 1

    def start(self) -> bool:
        if self._running:
            return True
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            # На Windows SO_REUSEADDR разрешает двум программам занять один порт
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            sock.bind(("127.0.0.1" if self.role == "user" else "0.0.0.0", self.port))
            sock.listen(32)
        except OSError as e:
            self.log(tr("Не удалось открыть порт %d: %s") % (self.port, e))
            return False
        self._server_sock = sock
        self._running = True
        threading.Thread(target=self._accept_loop, args=(sock,), daemon=True).start()
        if self.role != "user":
            threading.Thread(target=self._background_loop, daemon=True).start()
        self.log(tr("Агент %s запущен: %s:%d (%s)") % (APP_VERSION, self.tailscale_ip, self.port, self.hostname))
        return True

    def stop(self):
        self._running = False
        sock, self._server_sock = self._server_sock, None
        if sock:
            sock.close()
        if self.web:
            self.web.stop()
            self.web = None
        with self._lock:
            sessions, self.sessions = self.sessions, []
        for s in sessions:
            s.stop()
        self.notify_status()

    def _background_loop(self):
        """Загрузка процессора, адрес Tailscale и веб-пульт для телефона."""
        psutil.cpu_percent()
        tick = 0
        while self._running:
            if tick % 5 == 0:
                self.hostname, self.tailscale_ip = get_local_tailscale_info()
                self._sync_web()
            tick += 1
            time.sleep(2)
            self._cpu = psutil.cpu_percent()

    def _sync_web(self):
        from src.client.web import WebRemote
        ip = self.tailscale_ip
        try:
            in_tailnet = ipaddress.ip_address(ip) in ops.TAILSCALE_NET
        except ValueError:
            in_tailnet = False
        want = ip if self.setting("web_enabled") and in_tailnet else None
        if self.web and self.web.ip != want:
            self.web.stop()
            self.web = None
        if want and not self.web:
            web = WebRemote(self, want, WEB_PORT)
            if web.start():
                self.web = web
                self.log(tr("Пульт для телефона: http://%s:%d") % (want, WEB_PORT))

    def _accept_loop(self, listener):
        while self._running:
            try:
                sock, addr = listener.accept()
            except OSError:
                if not self._running:
                    break
                time.sleep(0.1)
                continue
            try:
                tune_socket(sock)
            except OSError:
                sock.close()
                continue
            self.add_session(sock, addr)

    def add_session(self, sock, addr, from_web: bool = False) -> ClientSession:
        session = ClientSession(sock, addr, self)
        session.from_web = from_web
        with self._lock:
            self.sessions.append(session)
        session.start()
        return session

    def on_session_closed(self, session: ClientSession):
        with self._lock:
            if session in self.sessions:
                self.sessions.remove(session)
        self._drop_listener(session)
        if session.interactive:
            self.log(tr("Просмотр завершён: %s") % session.addr[0])
            self.notify_status()

    def viewers(self) -> int:
        with self._lock:
            return sum(1 for s in self.sessions if s.interactive)

    def add_status_listener(self, session: ClientSession):
        self._listeners.append(session)
        session.send({"type": "status", "viewers": self.viewers()})

    def _drop_listener(self, session: ClientSession):
        if session in self._listeners:
            self._listeners.remove(session)

    def notify_status(self):
        count = self.viewers()
        if self.status_callback:
            try:
                self.status_callback(count)
            except Exception:
                pass
        for s in list(self._listeners):
            s.send({"type": "status", "viewers": count})
