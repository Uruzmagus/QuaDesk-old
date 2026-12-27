# -*- coding: utf-8 -*-
"""
Одноразовые операции агента: каждая занимает отдельное соединение, поэтому
не мешает видео и мыши. Тип операции определяется первым пакетом:
  offer  - принять файл/папку          pull   - отдать файл/папку
  push   - отправить другому ПК        exec   - выполнить команду
  update - обновить самого агента
"""

from __future__ import annotations

import base64
import ipaddress
import json
import os
import shutil
import subprocess
import sys
import threading
import uuid
import time
import zipfile
from pathlib import Path

from src.common.lang import tr
from src.common import transfer
from src.common.config import get_desktop_path
from src.common.protocol import recv_packet, send_packet

NO_WINDOW = 0x08000000
USER_OPS = ("offer", "pull", "push", "exec")
ONE_SHOT = USER_OPS + ("update",)
TAILSCALE_NET = ipaddress.ip_network("100.64.0.0/10")


def is_admin_origin(ip: str, allow_lan: bool) -> bool:
    """Команды и обновления принимаем из Tailscale; из локальной сети - только с разрешения."""
    addr = ipaddress.ip_address(ip)
    return allow_lan or addr.is_loopback or addr in TAILSCALE_NET


def run_op(server, sock, first: dict) -> None:
    kind = first["type"]
    try:
        sock.settimeout(transfer.IO_TIMEOUT)
        {"offer": _op_offer, "pull": _op_pull, "push": _op_push,
         "exec": _op_exec, "update": _op_update}[kind](server, sock, first)
    except transfer.LinkLost:
        pass  # отправитель сам переподключится и продолжит
    except transfer.TransferError as e:
        server.log(tr("Передача не удалась: %s") % e)
        send_packet(sock, {"type": "error", "message": str(e)})
    except Exception as e:
        server.log(tr("Ошибка операции %s: %s") % (kind, e))
        send_packet(sock, {"type": "error", "message": "%s: %s" % (kind, e)})


# ------------------------------------------------------------------ файлы

def _dest_dir(server, header: dict) -> Path:
    from src.common.win_shell import get_drop_target_folder_at_point
    if header.get("dest_dir"):
        return Path(header["dest_dir"])
    if header.get("drop_x") is not None and header.get("drop_y") is not None:
        return Path(get_drop_target_folder_at_point(int(header["drop_x"]), int(header["drop_y"])))
    folder = Path(server.incoming_dir)
    return folder if folder.is_dir() else get_desktop_path()


def _op_offer(server, sock, header):
    from src.common.win_shell import set_clipboard_files
    saved = transfer.receive_path(sock, header, _dest_dir(server, header))
    server.log(tr("Получено: %s") % saved)
    if server.auto_clipboard_on_receive:
        set_clipboard_files([str(saved)])


def _op_pull(server, sock, header):
    path = Path(header.get("path", ""))
    transfer.send_path(sock, path, {})
    server.log(tr("Отправлено: %s") % path.name)


def _op_push(server, sock, header):
    """Этот ПК сам отправляет файл другому ПК; Центр получает только ход передачи."""
    path = Path(header.get("path", ""))
    cancel = threading.Event()
    state = {"next": 0.0}

    def watch():
        # Центр закрыл соединение или прислал отмену
        while not cancel.is_set():
            pkt = recv_packet(sock)
            if pkt is None or pkt[0].get("type") == "cancel":
                cancel.set()

    def progress(sent, total):
        now = time.monotonic()
        if now >= state["next"] or sent >= total:
            state["next"] = now + 0.2
            send_packet(sock, {"type": "progress", "sent": sent, "total": total})

    route = dict(header["route"])
    try:
        # Сразу выясняем, видит ли этот ПК получателя: если нет, Центр передаст через себя
        probe = transfer.open_agent_socket(route, timeout=4)
        try:
            # В чужой локальной сети по тому же адресу может быть другой компьютер
            send_packet(probe, {"type": "ping"})
            pong = recv_packet(probe)
        finally:
            probe.close()
        if pong is None or pong[0].get("hostname") != header.get("expect"):
            raise transfer.LinkLost(tr("по этому адресу отвечает другой компьютер"))
    except (transfer.LinkLost, transfer.TransferError) as e:
        send_packet(sock, {"type": "unreachable", "message": str(e)})
        return
    sock.settimeout(None)
    threading.Thread(target=watch, daemon=True).start()
    try:
        saved = transfer.with_retries(
            route, lambda s: transfer.send_path(s, path, header.get("dest") or {}, progress, cancel), cancel)
    finally:
        cancel.set()
    send_packet(sock, {"type": "done", "saved": saved})
    server.log(tr("Отправлено напрямую на %s: %s") % (route["ip"], path.name))


# ---------------------------------------------------------------- команды

def _op_exec(server, sock, header):
    """Выполняет команду от имени вошедшего пользователя и отдаёт вывод по мере появления."""
    command = str(header.get("command", ""))
    timeout = min(3600, max(1, int(header.get("timeout", 120))))
    env = dict(os.environ)
    if header.get("shell") == "powershell":
        script = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ProgressPreference='SilentlyContinue'; " + command
        args = ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                "-EncodedCommand", base64.b64encode(script.encode("utf-16-le")).decode()]
    else:
        # Внешний cmd включает UTF-8 ещё до запуска команды. Сама команда идёт через
        # переменную, поэтому кавычки и & в ней не ломают разбор строки
        args = 'cmd.exe /d /v:on /s /c "chcp 65001>nul & cmd.exe /d /v:off /s /c "!QUADESK_CMD!""'
        env["QUADESK_CMD"] = command
    server.log(tr("Команда из Центра: %s") % command[:200])
    proc = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            creationflags=NO_WINDOW, cwd=str(Path.home()), env=env)
    reason = []

    def kill(why):
        if proc.poll() is None:
            reason.append(why)
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                           capture_output=True, creationflags=NO_WINDOW)

    timer = threading.Timer(timeout, kill, ("timeout",))
    timer.daemon = True
    timer.start()

    def watch():
        sock.settimeout(None)
        recv_packet(sock)  # отмена или закрытое соединение
        kill("cancel")

    threading.Thread(target=watch, daemon=True).start()
    import codecs
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    try:
        while True:
            raw = proc.stdout.read1(65536)
            text = decoder.decode(raw, final=not raw)
            if text and not send_packet(sock, {"type": "exec_out", "text": text}):
                kill("cancel")
            if not raw:
                break
        code = proc.wait()
    finally:
        timer.cancel()
        proc.stdout.close()
    send_packet(sock, {"type": "exec_end", "code": code, "reason": reason[0] if reason else ""})


# -------------------------------------------------------------- обновление

UPDATE_MARK = "quadesk_package.json"


def _op_update(server, sock, header):
    """Принимает пакет обновления (zip), проверяет и подменяет папку программы."""
    if not getattr(sys, "frozen", False):
        raise transfer.TransferError(tr("Агент запущен из исходников, обновлять нечего"))
    # Папка внутри каталога программы: у неё те же права, что и у самой программы
    app_dir = Path(sys.executable).resolve().parent
    # Не mkdtemp: он закрывает папку от остальных пользователей, и новая версия у них не запустилась бы
    work = app_dir.parent / ("quadesk_update_" + uuid.uuid4().hex[:8])
    work.mkdir()
    try:
        send_packet(sock, {"type": "update_ready"})
        pkt = recv_packet(sock)
        if pkt is None or pkt[0].get("type") != "offer":
            raise transfer.TransferError(tr("Пакет обновления не получен"))
        package = transfer.receive_path(sock, pkt[0], work)
        meta = read_package(package)
        flavor = package_flavor()
        if meta["flavor"] != flavor:
            raise transfer.TransferError(tr("Пакет для %s, а здесь %s") % (meta["flavor"], flavor))
        stage = work / "new"
        with zipfile.ZipFile(str(package)) as zf:
            zf.extractall(str(stage))
        if not (stage / Path(sys.executable).name).is_file():
            raise transfer.TransferError(tr("В пакете нет %s") % Path(sys.executable).name)
    except BaseException:
        shutil.rmtree(str(work), ignore_errors=True)
        raise
    send_packet(sock, {"type": "update_ok", "version": meta["version"]})
    server.log(tr("Обновление до версии %s, агент перезапускается") % meta["version"])
    start_update_script(work, stage, app_dir, server.role == "core")


def package_flavor() -> str:
    return "win7" if sys.version_info < (3, 9) else "win10"


def read_package(path: Path) -> dict:
    try:
        with zipfile.ZipFile(str(path)) as zf:
            meta = json.loads(zf.read(UPDATE_MARK).decode("utf-8"))
        return {"version": str(meta["version"]), "flavor": str(meta["flavor"])}
    except (OSError, KeyError, ValueError, zipfile.BadZipFile):
        raise transfer.TransferError(tr("Это не пакет обновления QuaDesk"))


def start_update_script(work: Path, stage: Path, app_dir: Path, service: bool) -> None:
    """
    Скрипт ждёт выхода агента, меняет папки местами и запускает новую версию.
    Если новая версия не ответила на порту, возвращает старую.
    В самом скрипте только латиница: на кириллице в UTF-8 cmd теряет место чтения файла,
    поэтому пути передаются через переменные окружения.
    """
    from src.common.config import AGENT_TASK, DEFAULT_PORT, SERVICE_NAME
    stop = "sc stop %TG_SERVICE% >nul 2>&1\n" if service else ""
    start = "sc start %TG_SERVICE% >nul 2>&1\n" if service else ""
    start += 'schtasks /Run /TN "%TG_TASK%" >nul 2>&1\n'
    if not service:
        start += 'if errorlevel 1 start "" "%TG_APP%\\%TG_EXE%" --minimized\n'
    kill = 'taskkill /F /IM "%TG_EXE%" >nul 2>&1\n'
    text = (
        "@echo off\nset \"PATH=%SystemRoot%\\System32;%SystemRoot%\"\nping -n 3 127.0.0.1 >nul\n" + stop + kill +
        "set N=0\n:swap\nping -n 2 127.0.0.1 >nul\n"
        'move /y "%TG_APP%" "%TG_WORK%\\old" >nul 2>&1\n'
        "if not errorlevel 1 goto moved\n"
        "set /a N+=1\n" + kill +
        "if %N% LSS 20 goto swap\ngoto start\n"
        ':moved\nmove /y "%TG_NEW%" "%TG_APP%" >nul 2>&1\n'
        'if errorlevel 1 move /y "%TG_WORK%\\old" "%TG_APP%" >nul 2>&1\n'
        ":start\n" + start +
        "set N=0\n:check\nping -n 3 127.0.0.1 >nul\n"
        'netstat -an | find ":%TG_PORT% " | find "LISTEN" >nul && goto end\n'
        "set /a N+=1\nif %N% LSS 12 goto check\n"
        'if not exist "%TG_WORK%\\old" goto end\n' + stop + kill +
        "ping -n 3 127.0.0.1 >nul\n"
        'move /y "%TG_APP%" "%TG_WORK%\\failed" >nul 2>&1\n'
        'move /y "%TG_WORK%\\old" "%TG_APP%" >nul 2>&1\n' + start +
        ':end\n(goto) 2>nul & rmdir /s /q "%TG_WORK%"\n'
    )
    script = work / "update.cmd"
    script.write_bytes(text.replace("\n", "\r\n").encode("ascii"))
    env = dict(os.environ, TG_APP=str(app_dir), TG_WORK=str(work), TG_NEW=str(stage), TG_PORT=str(DEFAULT_PORT),
               TG_EXE=Path(sys.executable).name, TG_SERVICE=SERVICE_NAME, TG_TASK=AGENT_TASK)
    # Новая копия не должна принять себя за дочерний процесс старой
    for key in [k for k in env if k.startswith(("_MEI", "_PYI"))]:
        del env[key]
    subprocess.Popen('cmd.exe /d /s /c ""%s""' % script, creationflags=NO_WINDOW | 0x00000200, env=env,
                     cwd=str(app_dir.parent), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)


# ---------------------------------------------------------- включение по сети

def local_macs() -> list:
    """MAC-адреса физических адаптеров с локальным IPv4 - для Wake-on-LAN."""
    import psutil
    import socket
    out = []
    stats = psutil.net_if_stats()
    for name, addrs in psutil.net_if_addrs().items():
        mac = ip = ""
        for a in addrs:
            if a.family == psutil.AF_LINK:
                mac = a.address.replace("-", ":").upper()
            elif a.family == socket.AF_INET:
                ip = a.address
        if not mac or not ip or len(mac) != 17 or not (name in stats and stats[name].isup):
            continue
        addr = ipaddress.ip_address(ip)
        if addr.is_loopback or addr.is_link_local or addr in TAILSCALE_NET or not addr.is_private:
            continue
        out.append(mac)
    return out


def send_wol(mac: str) -> int:
    """Рассылает "магический пакет" во все локальные сети этого ПК."""
    import psutil
    import socket
    raw = bytes.fromhex(mac.replace(":", "").replace("-", ""))
    if len(raw) != 6:
        raise ValueError(tr("Неверный MAC-адрес"))
    packet = b"\xff" * 6 + raw * 16
    sent = 0
    for addrs in psutil.net_if_addrs().values():
        for a in addrs:
            if a.family != socket.AF_INET or not a.netmask or a.address.startswith("127."):
                continue
            try:
                net = ipaddress.ip_network("%s/%s" % (a.address, a.netmask), strict=False)
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                    s.bind((a.address, 0))
                    for port in (9, 7):
                        s.sendto(packet, (str(net.broadcast_address), port))
                sent += 1
            except (OSError, ValueError):
                continue
    return sent
