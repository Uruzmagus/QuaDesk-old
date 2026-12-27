# -*- coding: utf-8 -*-
"""
Интеграция с Windows Shell API (Win32 + COM + Clipboard CF_HDROP):
1. Определение открытой папки Проводника или Рабочего стола в точке экрана (X, Y),
   куда пользователь бросил файл на удаленном рабочем столе.
2. Захват пути выделенного файла/папки прямо с Рабочего стола или из окна Проводника
   в точке (X, Y), откуда пользователь начал перетаскивание между компьютерами.
3. Чтение и запись файлов (CF_HDROP) и текста в системный буфер обмена Windows.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import os
import struct
import time
import urllib.parse
from pathlib import Path
from typing import Optional

from src.common.config import get_desktop_path


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def get_root_hwnd_at_point(x: int, y: int) -> int:
    """Возвращает HWND корневого окна в экранных координатах (x, y)."""
    try:
        user32 = ctypes.windll.user32
        pt = POINT(int(x), int(y))
        hwnd = user32.WindowFromPoint(pt)
        if not hwnd:
            return 0
        GA_ROOT = 2
        root = user32.GetAncestor(hwnd, GA_ROOT)
        return root or hwnd
    except Exception:
        return 0


def get_drop_target_folder_at_point(x: int, y: int) -> str:
    """
    Определяет папку назначения на удаленном ПК в точке сброса (x, y) или по активному окну.
    Если в точке (x, y) или на переднем плане открыто окно Проводника Windows — возвращает путь этой папки!
    Иначе возвращает путь к Рабочему столу.
    """
    default_desktop = str(get_desktop_path())
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        try:
            candidate_hwnds: list[int] = []
            if x >= 0 and y >= 0:
                pt_hwnd = get_root_hwnd_at_point(x, y)
                if pt_hwnd:
                    candidate_hwnds.append(int(pt_hwnd))
            try:
                fg_hwnd = int(ctypes.windll.user32.GetForegroundWindow() or 0)
                if fg_hwnd and fg_hwnd not in candidate_hwnds:
                    candidate_hwnds.append(fg_hwnd)
            except Exception:
                pass

            if not candidate_hwnds:
                return default_desktop

            shell = win32com.client.Dispatch("Shell.Application")
            explorer_windows = []
            for win in shell.Windows():
                try:
                    explorer_windows.append((int(win.HWND), win))
                except Exception:
                    continue

            for target_hwnd in candidate_hwnds:
                for win_hwnd, win in explorer_windows:
                    if win_hwnd == target_hwnd:
                        # Пробуем получить путь через Document.Folder.Self.Path
                        try:
                            folder_path = win.Document.Folder.Self.Path
                            if folder_path and os.path.isdir(folder_path):
                                return folder_path
                        except Exception:
                            pass
                        # Fallback через LocationURL (file:///C:/...)
                        try:
                            loc_url = str(win.LocationURL or "")
                            if loc_url.startswith("file:///"):
                                parsed = urllib.parse.unquote(loc_url[8:]).replace("/", "\\")
                                if os.path.isdir(parsed):
                                    return parsed
                        except Exception:
                            pass
        finally:
            pythoncom.CoUninitialize()
    except Exception:
        pass
    return default_desktop


def get_clipboard_sequence_number() -> int:
    """Возвращает системный счетчик изменений буфера обмена Windows."""
    try:
        return int(ctypes.windll.user32.GetClipboardSequenceNumber())
    except Exception:
        return 0


def get_clipboard_files() -> list[str]:
    """Читает список скопированных файлов (CF_HDROP) из буфера обмена Windows."""
    files: list[str] = []
    try:
        import win32clipboard
        import win32con

        win32clipboard.OpenClipboard()
        try:
            if win32clipboard.IsClipboardFormatAvailable(win32con.CF_HDROP):
                data = win32clipboard.GetClipboardData(win32con.CF_HDROP)
                if data:
                    files = [str(p) for p in data if os.path.exists(p)]
        finally:
            win32clipboard.CloseClipboard()
    except Exception:
        pass
    return files


def set_clipboard_files(file_paths: list[str]) -> bool:
    """Помещает список файлов (CF_HDROP) в буфер обмена Windows (для нативного Ctrl+V)."""
    valid_paths = [os.path.abspath(p) for p in file_paths if os.path.exists(p)]
    if not valid_paths:
        return False
    try:
        import win32clipboard
        import win32con

        # Структура DROPFILES:
        # DWORD pFiles (20 байт смещение)
        # POINT pt (8 байт)
        # BOOL fNC (4 байта)
        # BOOL fWide (4 байта = 1 для Unicode UTF-16LE)
        offset = 20
        dropfiles_header = struct.pack("IiiII", offset, 0, 0, 0, 1)
        joined_paths = "\0".join(valid_paths) + "\0\0"
        payload = dropfiles_header + joined_paths.encode("utf-16le")

        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32con.CF_HDROP, payload)
        finally:
            win32clipboard.CloseClipboard()
        return True
    except Exception:
        return False


def get_clipboard_text() -> str:
    """Читает текст из буфера обмена Windows."""
    try:
        import win32clipboard
        import win32con

        win32clipboard.OpenClipboard()
        try:
            if win32clipboard.IsClipboardFormatAvailable(win32con.CF_UNICODETEXT):
                data = win32clipboard.GetClipboardData(win32con.CF_UNICODETEXT)
                return str(data or "")
        finally:
            win32clipboard.CloseClipboard()
    except Exception:
        pass
    return ""


def set_clipboard_text(text: str) -> bool:
    """Записывает текст в буфер обмена Windows."""
    try:
        import win32clipboard
        import win32con

        win32clipboard.OpenClipboard()
        try:
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardData(win32con.CF_UNICODETEXT, text)
        finally:
            win32clipboard.CloseClipboard()
        return True
    except Exception:
        return False


def get_selected_files_at_point(x: Optional[int] = None, y: Optional[int] = None, click_first: bool = True) -> list[str]:
    """
    Определяет выбранный файл(ы) или папку на Рабочем столе или в окне Проводника Windows.
    Если переданы координаты (x, y) и click_first=True, сначала кликает в (x, y),
    чтобы выделить иконку под курсором, затем опрашивает Shell COM и буфер выделения.
    """
    selected: list[str] = []

    if x is not None and y is not None and click_first:
        try:
            user32 = ctypes.windll.user32
            user32.SetCursorPos(int(x), int(y))
            MOUSEEVENTF_LEFTDOWN = 0x0002
            MOUSEEVENTF_LEFTUP = 0x0004
            user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, 0)
            user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, 0)
            time.sleep(0.06)
        except Exception:
            pass

    # 1. Пробуем получить выделенные элементы через COM Shell.Application для активного окна Проводника
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        try:
            target_hwnd = get_root_hwnd_at_point(x, y) if (x is not None and y is not None) else ctypes.windll.user32.GetForegroundWindow()
            shell = win32com.client.Dispatch("Shell.Application")
            for win in shell.Windows():
                try:
                    if int(win.HWND) == int(target_hwnd):
                        items = win.Document.SelectedItems()
                        for item in items:
                            p = str(item.Path)
                            if p and os.path.exists(p):
                                selected.append(p)
                        if selected:
                            return selected
                except Exception:
                    continue
        finally:
            pythoncom.CoUninitialize()
    except Exception:
        pass

    # 2. Универсальный метод (работает и на Рабочем столе Progman/WorkerW, и в любом файловом менеджере):
    # Отправляем быстрый Ctrl+C и считываем CF_HDROP
    try:
        user32 = ctypes.windll.user32
        VK_CONTROL = 0x11
        VK_C = 0x43
        KEYEVENTF_KEYUP = 0x0002

        user32.keybd_event(VK_CONTROL, 0, 0, 0)
        user32.keybd_event(VK_C, 0, 0, 0)
        time.sleep(0.03)
        user32.keybd_event(VK_C, 0, KEYEVENTF_KEYUP, 0)
        user32.keybd_event(VK_CONTROL, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.06)

        clip_files = get_clipboard_files()
        if clip_files:
            return clip_files
    except Exception:
        pass

    return selected
