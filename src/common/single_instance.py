# -*- coding: utf-8 -*-
"""
Защита от запуска дубликатов приложений QuaDesk (Single Instance через Windows Named Mutex).
Если программа уже запущена, новая копия не создаёт вторую иконку в трее и не грузит систему,
а просто выводит уже открытое окно на передний план и сразу завершается.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from typing import Optional

ERROR_ALREADY_EXISTS = 183
SW_SHOW = 5
SW_RESTORE = 9


def _focus_existing_window(title_substring: str) -> None:
    """Находит уже запущенное окно по части заголовка и выводит его на передний план."""
    if not title_substring or os.name != "nt":
        return
    try:
        user32 = ctypes.windll.user32
        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
        user32.EnumWindows.restype = wintypes.BOOL
        user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
        user32.GetWindowTextLengthW.restype = ctypes.c_int
        user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
        user32.GetWindowTextW.restype = ctypes.c_int
        user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
        user32.ShowWindow.restype = wintypes.BOOL
        user32.SetForegroundWindow.argtypes = [wintypes.HWND]
        user32.SetForegroundWindow.restype = wintypes.BOOL

        target_low = title_substring.lower()
        found_hwnd = [0]

        def _enum_cb(hwnd, _lparam):
            length = user32.GetWindowTextLengthW(hwnd)
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                if target_low in buf.value.lower():
                    found_hwnd[0] = int(hwnd)
                    return False
            return True

        cb = WNDENUMPROC(_enum_cb)
        user32.EnumWindows(cb, 0)

        if found_hwnd[0]:
            hwnd = wintypes.HWND(found_hwnd[0])
            user32.ShowWindow(hwnd, SW_SHOW)
            user32.ShowWindow(hwnd, SW_RESTORE)
            user32.SetForegroundWindow(hwnd)
    except Exception:
        pass


def acquire_single_instance(mutex_name: str, window_title_substring: str = "") -> Optional[int]:
    """
    Пытается захватить именованный мьютекс Windows.
    Возвращает дескриптор мьютекса, если это первый экземпляр;
    возвращает None, если программа уже запущена (и выводит существующее окно на передний план).
    """
    if os.name != "nt":
        return 1
    try:
        kernel32 = ctypes.windll.kernel32
        kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        kernel32.CreateMutexW.restype = wintypes.HANDLE
        kernel32.GetLastError.argtypes = []
        kernel32.GetLastError.restype = wintypes.DWORD
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        # Копия на другом порту (проверки) не мешает основной
        port = os.environ.get("QUADESK_PORT")
        if port:
            mutex_name, window_title_substring = mutex_name + "_" + port, ""
        handle = kernel32.CreateMutexW(None, False, mutex_name)
        last_err = kernel32.GetLastError()
        if not handle:
            return 1
        if last_err == ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            _focus_existing_window(window_title_substring)
            return None
        return int(handle)
    except Exception:
        return 1
