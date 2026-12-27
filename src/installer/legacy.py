# -*- coding: utf-8 -*-
"""QuaDesk раньше назывался TailGrid и занимал тот же порт: перед установкой агента убираем старую службу."""

import subprocess
import winreg

OLD_SERVICE, OLD_TASK = "TailGridAgent", "TailGridClientAgent"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _run(*args) -> int:
    return subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          creationflags=0x08000000).returncode


def remove_old_agent() -> bool:
    """Останавливает старого агента и его автозапуск. Файлы и настройки не трогает."""
    found = _run("sc", "query", OLD_SERVICE) == 0
    if found:
        _run("sc", "stop", OLD_SERVICE)
        _run("sc", "delete", OLD_SERVICE)
    if _run("schtasks", "/Query", "/TN", OLD_TASK) == 0:
        found = True
        _run("schtasks", "/Delete", "/TN", OLD_TASK, "/F")
    for name in (OLD_TASK, "TailGrid_Client"):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, name)
        except OSError:
            pass
    if found:
        for image in ("TailGridClient.exe", "TailGridClient-Win7.exe"):
            _run("taskkill", "/F", "/IM", image)
    return found


def password_from_args(args: list):
    """--password=... или --no-password для тихой установки; None - в аргументах ничего нет."""
    for arg in args:
        if arg.startswith("--password="):
            return arg[len("--password="):]
        if arg == "--no-password":
            return ""
    return None
