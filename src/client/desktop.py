# -*- coding: utf-8 -*-
"""Рабочие столы Windows (обычный / экран входа / UAC), курсор и ввод."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

HANDLE = ctypes.c_void_p
user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
user32.OpenInputDesktop.restype = HANDLE
user32.CloseDesktop.argtypes = [HANDLE]
user32.SetThreadDesktop.argtypes = [HANDLE]
user32.GetUserObjectInformationW.argtypes = [HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD,
                                             ctypes.POINTER(wintypes.DWORD)]
user32.LoadCursorW.argtypes = [HANDLE, ctypes.c_void_p]
user32.LoadCursorW.restype = HANDLE

GENERIC_ALL = 0x10000000
UOI_NAME = 2


class DesktopFollower:
    """
    Привязывает текущий поток к рабочему столу, который сейчас виден.
    Работает только у процесса службы (SYSTEM): именно так видны экран входа и окна UAC.
    У каждого потока должен быть свой экземпляр.
    """

    def __init__(self, enabled: bool):
        self.enabled = enabled
        self.name = ""
        self._handle = None

    def follow(self) -> bool:
        """Возвращает True, если рабочий стол сменился."""
        if not self.enabled:
            return False
        handle = user32.OpenInputDesktop(0, False, GENERIC_ALL)
        if not handle:
            return False
        buf = ctypes.create_unicode_buffer(128)
        need = wintypes.DWORD()
        user32.GetUserObjectInformationW(handle, UOI_NAME, buf, ctypes.sizeof(buf), ctypes.byref(need))
        if buf.value == self.name or not user32.SetThreadDesktop(handle):
            user32.CloseDesktop(handle)
            return False
        old, self._handle = self._handle, handle
        if old:
            user32.CloseDesktop(old)
        first = not self.name
        self.name = buf.value
        return not first


# ------------------------------------------------------------------ курсор

class CURSORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("flags", wintypes.DWORD),
                ("hCursor", HANDLE), ("pt", wintypes.POINT)]


user32.GetCursorInfo.argtypes = [ctypes.POINTER(CURSORINFO)]

_SHAPES = {32512: "arrow", 32513: "ibeam", 32514: "wait", 32515: "cross", 32642: "nwse", 32643: "nesw",
           32644: "ew", 32645: "ns", 32646: "move", 32648: "no", 32649: "hand", 32650: "progress"}
_shape_by_handle: dict = {}


def get_cursor():
    """(x, y, форма) в координатах виртуального экрана; форма "hidden", если курсор скрыт."""
    if not _shape_by_handle:
        for ident, shape in _SHAPES.items():
            _shape_by_handle[user32.LoadCursorW(None, ident)] = shape
    info = CURSORINFO()
    info.cbSize = ctypes.sizeof(info)
    if not user32.GetCursorInfo(ctypes.byref(info)):
        return None
    shape = _shape_by_handle.get(info.hCursor, "arrow") if info.flags & 1 else "hidden"
    return info.pt.x, info.pt.y, shape


# -------------------------------------------------------------------- ввод

class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wintypes.WORD), ("wScan", wintypes.WORD), ("dwFlags", wintypes.DWORD),
                ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD), ("time", wintypes.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _U(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", wintypes.DWORD), ("u", _U)]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.c_void_p, ctypes.c_int]
user32.SendInput.restype = wintypes.UINT

KEYUP, EXTENDED, UNICODE = 0x0002, 0x0001, 0x0004
EXTENDED_VKS = frozenset((0x5B, 0x5C, 0x5D, 0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E,
                          0xA3, 0xA5, 0x6F, 0x90))


def _send(items) -> int:
    if not items:
        return 0
    arr = (INPUT * len(items))(*items)
    return user32.SendInput(len(items), arr, ctypes.sizeof(INPUT))


def _key(vk, scan, flags):
    item = INPUT(type=1)
    item.ki = KEYBDINPUT(vk, scan, flags, 0, 0)
    return item


def send_vk(vk: int, down: bool, scan: int = 0, extended: bool = False) -> None:
    flags = (0 if down else KEYUP) | (EXTENDED if extended or vk in EXTENDED_VKS else 0)
    _send([_key(vk, scan or user32.MapVirtualKeyW(vk, 0), flags)])


def send_text(text: str) -> None:
    raw = text.encode("utf-16-le", "surrogatepass")
    items = []
    for i in range(0, len(raw), 2):
        unit = raw[i] | raw[i + 1] << 8
        items += [_key(0, unit, UNICODE), _key(0, unit, UNICODE | KEYUP)]
    _send(items)


_BUTTONS = {"left": (0x0002, 0x0004, 0), "right": (0x0008, 0x0010, 0), "middle": (0x0020, 0x0040, 0),
            "x1": (0x0080, 0x0100, 1), "x2": (0x0080, 0x0100, 2)}
_MOVE = 0x0001 | 0x8000 | 0x4000  # MOVE | ABSOLUTE | VIRTUALDESK


def send_mouse(x: int, y: int, button: str = "", down: bool = True, wheel: int = 0, hwheel: int = 0) -> None:
    """Перемещает мышь в (x, y) виртуального экрана и при необходимости жмёт кнопку или крутит колесо."""
    metric = user32.GetSystemMetrics
    vx, vy, vw, vh = metric(76), metric(77), max(2, metric(78)), max(2, metric(79))
    dx = ((x - vx) * 65536 + 32768) // vw
    dy = ((y - vy) * 65536 + 32768) // vh
    items = []

    def add(flags, data=0, pos=(0, 0)):
        item = INPUT(type=0)
        item.mi = MOUSEINPUT(pos[0], pos[1], data & 0xFFFFFFFF, flags, 0, 0)
        items.append(item)

    add(_MOVE, pos=(dx, dy))
    if button in _BUTTONS:
        down_flag, up_flag, data = _BUTTONS[button]
        add(down_flag if down else up_flag, data)
    if wheel:
        add(0x0800, wheel)
    if hwheel:
        add(0x1000, hwheel)
    _send(items)


def is_down(vk: int) -> bool:
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def release_modifiers() -> None:
    """Отпускает только те модификаторы, которые действительно зажаты."""
    for vk in (0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C):
        if is_down(vk):
            send_vk(vk, False)


def request_sas() -> bool:
    """Просит службу нажать настоящий Ctrl+Alt+Del."""
    from src.common.config import SAS_EVENT
    kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.OpenEventW.restype = HANDLE
    kernel32.SetEvent.argtypes = [HANDLE]
    kernel32.CloseHandle.argtypes = [HANDLE]
    event = kernel32.OpenEventW(0x0002, False, SAS_EVENT)
    if not event:
        return False
    ok = bool(kernel32.SetEvent(event))
    kernel32.CloseHandle(event)
    return ok
