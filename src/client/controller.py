# -*- coding: utf-8 -*-
"""Связывает окно в трее со службой: выбирает роль агента и показывает состояние службы."""

from __future__ import annotations

import ctypes
import os
import socket
import subprocess
import sys
import threading
import time

from src.common.lang import tr
from src.client.agent_server import QuaDeskAgentServer
from src.common.config import DEFAULT_PORT, SERVICE_NAME
from src.common.protocol import recv_packet, send_packet


def service_running() -> bool:
    try:
        from src.client.service import service_running as check
        return check()
    except Exception:
        return False


LOGIN_TEXT = {
    "password": tr("Вход: по паролю"),
    "open": tr("Вход: без пароля"),
    "unset": tr("Пароль не задан, подключиться нельзя"),
    "": tr("Агент не отвечает"),
}


def service_installed() -> bool:
    return subprocess.run(["sc", "query", SERVICE_NAME], capture_output=True, creationflags=0x08000000).returncode == 0


def login_state() -> str:
    """Как сейчас входят на этот ПК: "password", "open", "unset" или "" - агент не отвечает."""
    from src.common.tailscale import probe_agent
    info = probe_agent("127.0.0.1")
    if info is None:
        return ""
    if not info.get("auth"):
        return "open"
    return "unset" if info["auth"].get("unset") else "password"


def change_password() -> None:
    """Окно пароля открывается с правами администратора: иначе ключ мог бы сменить кто угодно на этом ПК."""
    from src.common.tailscale_setup import run_elevated
    script = "" if getattr(sys, "frozen", False) else '"%s" ' % os.path.abspath(sys.argv[0])
    run_elevated(sys.executable, script + "--password")


class AgentController:
    def __init__(self, log_callback, status_callback):
        self._log, self._status = log_callback, status_callback
        self._running = False
        self.server = self._make(service_running())

    def _make(self, with_service: bool) -> QuaDeskAgentServer:
        # Когда работает служба, о зрителях сообщает она, а не этот процесс
        return QuaDeskAgentServer(role="user" if with_service else "solo", log_callback=self._log,
                                   status_callback=None if with_service else self._status)

    def start(self):
        self._running = True
        self.server.start()
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self):
        while self._running:
            role = "user" if service_running() else "solo"
            if role != self.server.role:
                old = self.server
                old.stop()
                self.server = self._make(role == "user")
                self.server.start()
            elif not self.server._running:
                self.server.start()
            if role == "user":
                self._follow_service()
            for _ in range(10):
                if self._running:
                    time.sleep(0.5)

    def _follow_service(self):
        """Читает журнал и число зрителей у службы, пока соединение живо."""
        try:
            sock = socket.create_connection(("127.0.0.1", DEFAULT_PORT), timeout=2)
        except OSError:
            return
        with sock:
            sock.settimeout(None)
            if not send_packet(sock, {"type": "subscribe_status"}):
                return
            while self._running:
                pkt = recv_packet(sock)
                if pkt is None:
                    break
                if pkt[0].get("type") == "status":
                    self._status(int(pkt[0].get("viewers", 0)))
                elif pkt[0].get("type") == "log":
                    self._log(pkt[0].get("line", ""))
        self._status(0)

    def quit(self) -> bool:
        """Полный выход. False - служба осталась работать, потому что нет прав её остановить."""
        self._running = False
        self.server.stop()
        if not service_running():
            return True
        if not ctypes.windll.shell32.IsUserAnAdmin():
            return False
        return subprocess.run(["sc", "stop", SERVICE_NAME], capture_output=True,
                              creationflags=0x08000000).returncode == 0
