# -*- coding: utf-8 -*-
"""
Проверка и установка Tailscale для мастеров установки (без GUI, совместимо с Python 3.8).
Установщик скачивается только с pkgs.tailscale.com, перед запуском проверяется подпись Tailscale Inc.
"""

from __future__ import annotations

import ctypes
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser
from ctypes import wintypes
from pathlib import Path

from src.common.lang import tr
from src.common.tailscale import find_tailscale_exe

BASE_URL = "https://pkgs.tailscale.com/stable/"
# Последние сборки требуют Windows 10; пакет 1.44.3 допускает Windows 7 SP1
LEGACY_VERSION = "1.44.3"
DOWNLOAD_PAGE = "https://tailscale.com/download/windows"
MACHINES_PAGE = "https://console.tailscale.com/admin/machines"
NO_WINDOW = 0x08000000


def installed_exe() -> str:
    """Путь к tailscale.exe или пустая строка."""
    path = find_tailscale_exe()
    return path if os.path.isfile(path) else (shutil.which(path) or "")


def _cli(*args, timeout=10):
    return subprocess.run([installed_exe(), *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=timeout, creationflags=NO_WINDOW)


def parse_state(status: dict, prefs: dict) -> dict:
    me = status.get("Self") or {}
    running = status.get("BackendState") == "Running"
    ip = next((i for i in status.get("TailscaleIPs") or me.get("TailscaleIPs") or [] if "." in i), "")
    expiry = str(me.get("KeyExpiry") or "")
    return {
        "installed": True,
        "backend": status.get("BackendState") or "",
        "connected": running and bool(ip),
        "ip": ip if running else "",
        # Пустые значения Tailscale в JSON не пишет: нет поля - режим выключен
        "unattended": bool(prefs.get("ForceDaemon")),
        "key_forever": running and (not expiry or expiry.startswith("0001-")),
        "key_until": expiry[:10],
    }


def read_state() -> dict:
    """Состояние Tailscale на этом ПК. Вызывать не из потока окна: команды могут отвечать секунды."""
    if not installed_exe():
        return {"installed": False, "backend": "", "connected": False, "ip": "", "unattended": False,
                "key_forever": False, "key_until": ""}
    status, prefs = {}, {}
    try:
        status = json.loads(_cli("status", "--json").stdout.decode("utf-8", "replace") or "{}")
        prefs = json.loads(_cli("debug", "prefs").stdout.decode("utf-8", "replace") or "{}")
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return parse_state(status, prefs)


def package_url() -> str:
    arch = (os.environ.get("PROCESSOR_ARCHITEW6432") or os.environ.get("PROCESSOR_ARCHITECTURE") or "x86").lower()
    if sys.getwindowsversion().major < 10:
        return "%stailscale-setup-%s-%s.msi" % (BASE_URL, LEGACY_VERSION, "amd64" if arch == "amd64" else "x86")
    return "%stailscale-setup-latest-%s.msi" % (BASE_URL, arch if arch in ("amd64", "arm64") else "x86")


def download(url: str, target: Path, progress) -> None:
    with urllib.request.urlopen(url, timeout=30) as src, open(str(target), "wb") as dst:
        total, done = int(src.headers.get("Content-Length") or 0), 0
        while True:
            block = src.read(1 << 18)
            if not block:
                break
            dst.write(block)
            done += len(block)
            progress(done, total)
    if total and done != total:
        raise RuntimeError(tr("Файл Tailscale скачался не полностью"))


def signed_by_tailscale(path: Path) -> bool:
    script = ("$s=Get-AuthenticodeSignature -LiteralPath $env:TG_FILE;"
              "if($s.Status -eq 'Valid' -and $s.SignerCertificate.Subject -like 'CN=Tailscale Inc.,*'){'TG-VALID'}")
    # Модули PowerShell 7 в PSModulePath ломают запуск Windows PowerShell 5
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    env["TG_FILE"] = str(path)
    exe = os.path.join(os.environ["SystemRoot"], r"System32\WindowsPowerShell\v1.0\powershell.exe")
    res = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-Command", script], env=env, timeout=90,
                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         creationflags=NO_WINDOW)
    return b"TG-VALID" in res.stdout


class _ExecInfo(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("fMask", ctypes.c_ulong), ("hwnd", wintypes.HWND),
                ("lpVerb", wintypes.LPCWSTR), ("lpFile", wintypes.LPCWSTR), ("lpParameters", wintypes.LPCWSTR),
                ("lpDirectory", wintypes.LPCWSTR), ("nShow", ctypes.c_int), ("hInstApp", wintypes.HINSTANCE),
                ("lpIDList", ctypes.c_void_p), ("lpClass", wintypes.LPCWSTR), ("hkeyClass", wintypes.HKEY),
                ("dwHotKey", wintypes.DWORD), ("hIcon", wintypes.HANDLE), ("hProcess", wintypes.HANDLE)]


def run_elevated(exe: str, params: str) -> int:
    """Запуск с правами администратора и ожидание; 1223 - пользователь отказал в запросе Windows."""
    shell, kernel = ctypes.WinDLL("shell32", use_last_error=True), ctypes.WinDLL("kernel32")
    info = _ExecInfo(fMask=0x40 | 0x100, lpVerb="runas", lpFile=exe, lpParameters=params, nShow=1)
    info.cbSize = ctypes.sizeof(info)
    if not shell.ShellExecuteExW(ctypes.byref(info)):
        return ctypes.get_last_error() or 1
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    code = wintypes.DWORD(1)
    kernel.WaitForSingleObject(info.hProcess, 0xFFFFFFFF)
    kernel.GetExitCodeProcess(info.hProcess, ctypes.byref(code))
    kernel.CloseHandle(info.hProcess)
    return code.value


def install(progress) -> None:
    """Скачивает и ставит Tailscale. progress(процент, текст). Ошибка - исключение с понятным текстом."""
    folder = Path(tempfile.mkdtemp(prefix="quadesk_ts_"))
    try:
        msi = folder / "tailscale.msi"
        progress(0, tr("Скачиваю Tailscale…"))
        last = [-1]

        def on_bytes(done, total):
            pct = done * 100 // total if total else 0
            if pct != last[0]:
                last[0] = pct
                progress(pct, tr("Скачиваю Tailscale: %d из %d МБ") % (done >> 20, total >> 20))

        try:
            download(package_url(), msi, on_bytes)
        except OSError as e:
            raise RuntimeError(tr("Не удалось скачать Tailscale: %s") % e)
        progress(100, tr("Проверяю подпись файла…"))
        if not signed_by_tailscale(msi):
            raise RuntimeError(tr("Подпись Tailscale Inc. не подтвердилась, файл не запущен"))
        progress(100, tr("Устанавливаю Tailscale…"))
        code = run_elevated(os.path.join(os.environ["SystemRoot"], "System32", "msiexec.exe"),
                            '/i "%s" /qn /norestart TS_NOLAUNCH=1' % msi)
        if code == 1223:
            raise RuntimeError(tr("Windows не получила разрешение на установку Tailscale"))
        if code not in (0, 3010) or not installed_exe():
            raise RuntimeError(tr("Установка Tailscale не удалась (код %d)") % code)
    finally:
        shutil.rmtree(str(folder), ignore_errors=True)
    gui = os.path.join(os.path.dirname(installed_exe()), "tailscale-ipn.exe")
    if os.path.isfile(gui):
        # Через Проводник, чтобы значок Tailscale не унаследовал права администратора
        subprocess.Popen([os.path.join(os.environ["SystemRoot"], "explorer.exe"), gui])


def _connect(command: str, open_url, timeout: int):
    """Возвращает (код, открыта ли страница входа, последние строки вывода)."""
    proc = subprocess.Popen([installed_exe(), command], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
    timer = threading.Timer(timeout, proc.kill)
    timer.start()
    lines, opened = [], False
    try:
        for raw in proc.stdout:
            line = raw.decode("utf-8", "replace").strip()
            lines.append(line)
            found = re.search(r"https://\S+", line)
            if found and not opened:
                opened = True
                open_url(found.group(0))
        return proc.wait(), opened, " ".join(lines[-2:])
    finally:
        timer.cancel()


def login(open_url=webbrowser.open, timeout=600) -> None:
    """Открывает в браузере страницу входа и ждёт, пока ПК подключится."""
    for _ in range(20):  # после установки служба отвечает не сразу
        state = read_state()
        if state["backend"] not in ("", "NoState", "Starting"):
            break
        time.sleep(1)
    if state["connected"]:
        return
    code, opened, text = _connect("up", open_url, timeout)
    if code and not opened:  # up отказывается, если раньше были особые настройки
        code, opened, text = _connect("login", open_url, timeout)
    if code:
        raise RuntimeError(tr("Вход не завершён. ") + ("" if opened else text))


def enable_unattended() -> None:
    res = _cli("set", "--unattended=true", timeout=20)
    if res.returncode:  # в старых версиях у set нет этого параметра
        res = _cli("up", "--unattended=true", timeout=20)
    if res.returncode:
        raise RuntimeError(res.stderr.decode("utf-8", "replace").strip()[:200] or tr("Tailscale не принял настройку"))


def steps(state: dict, mode: str) -> list:
    """Шаги настройки: ключ, заголовок, пояснение, кнопка, выполнен ли, доступен ли сейчас."""
    out = [
        {"key": "install", "title": tr("Установить Tailscale"), "button": tr("Установить"),
         "text": tr("Бесплатная программа, которая связывает ваши компьютеры в одну закрытую сеть."),
         "done": state["installed"], "ready": True},
        {"key": "login", "title": tr("Войти в аккаунт Tailscale"), "button": tr("Войти"),
         "text": (tr("Подключён, адрес этого ПК: %s") % state["ip"]) if state["connected"] else
                 tr("Откроется браузер. Войдите через Google, Microsoft или GitHub. "
                 "На всех компьютерах и телефоне нужен один и тот же аккаунт."),
         "done": state["connected"], "ready": state["installed"]},
    ]
    if mode == "client":
        out.append({"key": "unattended", "title": tr("Связь до входа в Windows"), "button": tr("Включить"),
                    "text": tr("Без этого после перезагрузки ПК недоступен, пока кто-нибудь не войдёт в Windows."),
                    "done": state["connected"] and state["unattended"], "ready": state["connected"]})
    until = (tr("Вход действует до %s, потом ПК пропадёт из сети. ") % state["key_until"]
             if state["connected"] and state["key_until"] and not state["key_forever"] else "")
    out.append({"key": "expiry", "title": tr("Отключить срок действия входа"), "button": tr("Открыть"),
                "text": tr("Бессрочный вход включён.") if state["key_forever"] else
                        until + tr("На сайте у этого ПК нажмите «⋯» справа → Disable key expiry."),
                "done": state["key_forever"], "ready": state["connected"]})
    return out


def next_hint(mode: str) -> str:
    if mode == "client":
        return (tr("Дальше: на главном компьютере поставьте QuaDesk-Control-Setup.exe и войдите в тот же "
                "аккаунт Tailscale. Этот ПК сам появится в списке слева."))
    return (tr("Дальше: на каждый ПК, которым хотите управлять, поставьте QuaDesk-Client-Setup.exe и войдите "
            "в тот же аккаунт Tailscale. ПК сами появятся в списке слева."))


def run_step(key: str, progress) -> None:
    if key == "install":
        install(progress)
    elif key == "login":
        progress(0, tr("Завершите вход в браузере, окно обновится само…"))
        login()
    elif key == "unattended":
        enable_unattended()
    elif key == "expiry":
        webbrowser.open(MACHINES_PAGE)
