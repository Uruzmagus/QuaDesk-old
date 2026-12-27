# -*- coding: utf-8 -*-
"""
Служба Windows "QuaDeskAgent". Держит в активном сеансе процесс агента с правами SYSTEM:
он видит экран входа и UAC и работает сразу после перезагрузки, ещё до входа в Windows.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import time
import winreg

from src.common.lang import tr
from src.common.config import DEFAULT_PORT, SAS_EVENT, SERVICE_NAME, WEB_PORT

import servicemanager
import win32api
import win32con
import win32event
import win32process
import win32profile
import win32security
import win32service
import win32serviceutil

NO_SESSION = 0xFFFFFFFF
POLICY_KEY = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Policies\System"


def service_running() -> bool:
    try:
        state = win32serviceutil.QueryServiceStatus(SERVICE_NAME)[1]
        return state in (win32service.SERVICE_RUNNING, win32service.SERVICE_START_PENDING)
    except win32service.error:
        return False


def _start_core(session: int):
    """Запускает агента с токеном SYSTEM, перенесённым в сеанс пользователя."""
    own = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.MAXIMUM_ALLOWED)
    token = win32security.DuplicateTokenEx(own, win32security.SecurityImpersonation, win32con.MAXIMUM_ALLOWED,
                                           win32security.TokenPrimary)
    win32security.SetTokenInformation(token, win32security.TokenSessionId, session)
    info = win32process.STARTUPINFO()
    info.lpDesktop = "winsta0\\default"
    env = win32profile.CreateEnvironmentBlock(token, False)
    process, thread, _, _ = win32process.CreateProcessAsUser(
        token, None, '"%s" --core' % sys.executable, None, None, False,
        win32con.CREATE_NO_WINDOW | win32con.CREATE_UNICODE_ENVIRONMENT, env, os.path.dirname(sys.executable), info)
    thread.Close()
    return process


class QuaDeskService(win32serviceutil.ServiceFramework):
    _svc_name_ = SERVICE_NAME
    _svc_display_name_ = "QuaDesk Agent"

    def __init__(self, args):
        super().__init__(args)
        self.stop_event = win32event.CreateEvent(None, True, False, None)

    def SvcStop(self):
        self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
        win32event.SetEvent(self.stop_event)

    SvcShutdown = SvcStop

    def SvcDoRun(self):
        sas = win32event.CreateEvent(None, False, False, SAS_EVENT)
        process, session, started = None, NO_SESSION, 0.0
        try:
            while True:
                active = ctypes.windll.kernel32.WTSGetActiveConsoleSessionId() & 0xFFFFFFFF
                alive = process is not None and \
                    win32event.WaitForSingleObject(process, 0) == win32event.WAIT_TIMEOUT
                if alive and active not in (session, NO_SESSION):
                    win32process.TerminateProcess(process, 0)
                    win32event.WaitForSingleObject(process, 3000)
                    alive = False
                if not alive and active != NO_SESSION and time.monotonic() - started > 2:
                    started = time.monotonic()
                    try:
                        process, session = _start_core(active), active
                    except Exception as e:
                        process = None
                        servicemanager.LogErrorMsg(tr("QuaDesk: агент не запустился: %s") % e)
                got = win32event.WaitForMultipleObjects([self.stop_event, sas], False, 1000)
                if got == win32event.WAIT_OBJECT_0:
                    break
                if got == win32event.WAIT_OBJECT_0 + 1:
                    ctypes.windll.LoadLibrary("sas.dll").SendSAS(False)
        finally:
            if process is not None:
                try:
                    win32process.TerminateProcess(process, 0)
                except win32process.error:
                    pass


def run_service() -> None:
    servicemanager.Initialize()
    servicemanager.PrepareToHostSingle(QuaDeskService)
    servicemanager.StartServiceCtrlDispatcher()


def _run(*args) -> int:
    return subprocess.run(args, capture_output=True, creationflags=0x08000000).returncode


def open_firewall() -> None:
    for name, port in (("QuaDesk Client Agent (%d)" % DEFAULT_PORT, DEFAULT_PORT),
                       ("QuaDesk Phone Remote (%d)" % WEB_PORT, WEB_PORT)):
        _run("netsh", "advfirewall", "firewall", "delete", "rule", "name=" + name)
        _run("netsh", "advfirewall", "firewall", "add", "rule", "name=" + name, "dir=in", "action=allow",
             "protocol=TCP", "localport=%d" % port, "profile=any")


def disable_service() -> int:
    """Режим без службы: агент работает только после входа пользователя."""
    _run("sc", "stop", SERVICE_NAME)
    time.sleep(1)
    _run("sc", "delete", SERVICE_NAME)
    open_firewall()
    return 0


def install_service() -> int:
    """Нужны права администратора. Ставит службу, правило брандмауэра и разрешение на Ctrl+Alt+Del."""
    manager = win32service.OpenSCManager(None, None, win32service.SC_MANAGER_ALL_ACCESS)
    path = '"%s" --service' % sys.executable
    try:
        try:
            handle = win32service.CreateService(
                manager, SERVICE_NAME, "QuaDesk Agent", win32service.SERVICE_ALL_ACCESS,
                win32service.SERVICE_WIN32_OWN_PROCESS, win32service.SERVICE_AUTO_START,
                win32service.SERVICE_ERROR_NORMAL, path, None, 0, None, None, None)
        except win32service.error as e:
            if e.winerror != 1073:  # уже установлена
                raise
            handle = win32service.OpenService(manager, SERVICE_NAME, win32service.SERVICE_ALL_ACCESS)
            win32service.ChangeServiceConfig(
                handle, win32service.SERVICE_NO_CHANGE, win32service.SERVICE_AUTO_START,
                win32service.SERVICE_NO_CHANGE, path, None, 0, None, None, None, None)
        win32service.ChangeServiceConfig2(handle, win32service.SERVICE_CONFIG_DESCRIPTION,
                                          tr("Удалённый доступ QuaDesk, включая экран входа в Windows"))
        win32service.ChangeServiceConfig2(handle, win32service.SERVICE_CONFIG_FAILURE_ACTIONS, {
            "ResetPeriod": 86400, "RebootMsg": None, "Command": None,
            "Actions": [(win32service.SC_ACTION_RESTART, 3000)] * 3})
        win32service.CloseServiceHandle(handle)
    finally:
        win32service.CloseServiceHandle(manager)
    with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, POLICY_KEY, 0,
                            winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as key:
        try:
            current = winreg.QueryValueEx(key, "SoftwareSASGeneration")[0]
        except FileNotFoundError:
            current = 0
        winreg.SetValueEx(key, "SoftwareSASGeneration", 0, winreg.REG_DWORD, int(current) | 1)
    open_firewall()
    _run("sc", "start", SERVICE_NAME)
    return 0


def uninstall_service() -> int:
    _run("sc", "stop", SERVICE_NAME)
    time.sleep(2)
    _run("sc", "delete", SERVICE_NAME)
    for port, name in ((DEFAULT_PORT, "QuaDesk Client Agent (%d)"), (WEB_PORT, "QuaDesk Phone Remote (%d)")):
        _run("netsh", "advfirewall", "firewall", "delete", "rule", "name=" + name % port)
    return 0


def _repair_rights() -> None:
    """Обновление с версии 2.0.0 оставляло папку доступной только администраторам. Возвращаем обычные права."""
    app = os.path.dirname(sys.executable)
    mark = os.path.join(app, "rights.ok")
    if getattr(sys, "frozen", False) and not os.path.exists(mark):
        _run("icacls", app, "/reset", "/T", "/C", "/Q")
        with open(mark, "w"):
            pass


def run_core() -> None:
    """Процесс, который запускает служба."""
    from src.client.agent_server import QuaDeskAgentServer
    try:
        _repair_rights()
    except OSError:
        pass
    server = QuaDeskAgentServer(role="core")
    while not server.start():
        time.sleep(3)
    while True:
        time.sleep(3600)
