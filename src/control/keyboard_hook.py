# -*- coding: utf-8 -*-
"""
Глобальный низкоуровневый перехватчик системных горячих клавиш (WH_KEYBOARD_LL) для QuaDesk.
Особенности:
- Строгие 64-битные типы Win32 API (LRESULT, WPARAM, LPARAM, HHOOK, HWND).
- Динамическая установка/снятие хука: активен ТОЛЬКО когда окно QuaDesk на переднем плане.
- Перехватывает ТОЛЬКО системные горячие клавиши, которые иначе перехватила бы локальная Windows
  (Win, Win+*, Alt+Tab, Alt+F4, Alt+Esc, Alt+Space, Ctrl+Esc, Ctrl+Shift+Esc, Ctrl+C/V).
- Обычный набор текста (русский, английский, цифры, знаки) проходит напрямую в Qt keyPressEvent,
  благодаря чему текст печатается идеально при любой раскладке и на любых версиях клиента!
- Асинхронная очередь отправки (SimpleQueue) — никогда не подвешивает систему.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import queue
import threading
from typing import Callable, Optional

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

# Корректные 64-битные типы для Windows x64 и x86
LRESULT = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t
HHOOK = ctypes.c_void_p

WH_KEYBOARD_LL = 13
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_QUIT = 0x0012
WM_APP_INSTALL_HOOK = 0x8001
WM_APP_REMOVE_HOOK = 0x8002
HC_ACTION = 0

# Коды виртуальных клавиш Windows (VK)
VK_LWIN = 0x5B
VK_RWIN = 0x5C
VK_TAB = 0x09
VK_ESCAPE = 0x1B
VK_SPACE = 0x20
VK_MENU = 0x12       # Alt
VK_LMENU = 0xA4
VK_RMENU = 0xA5
VK_CONTROL = 0x11    # Ctrl
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_SHIFT = 0x10      # Shift
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_F4 = 0x73
VK_C = 0x43
VK_V = 0x56


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

# Явно объявляем сигнатуры всех используемых функций Win32 API (критично для x64!)
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = HHOOK

user32.UnhookWindowsHookEx.argtypes = [HHOOK]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL

user32.CallNextHookEx.argtypes = [HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT

user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND

user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL

user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = wintypes.BOOL

user32.PeekMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT, wintypes.UINT]
user32.PeekMessageW.restype = wintypes.BOOL

user32.TranslateMessage.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.TranslateMessage.restype = wintypes.BOOL

user32.DispatchMessageW.argtypes = [ctypes.POINTER(wintypes.MSG)]
user32.DispatchMessageW.restype = LRESULT

kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD


class GlobalKeyboardHook:
    """
    Безопасный динамический хук WH_KEYBOARD_LL:
    - Устанавливается только при активном окне QuaDesk (set_active(True))
    - Полностью снимается при потере фокуса окном (set_active(False))
    - Перехватывает только системные горячие клавиши (Win, Alt+Tab, Alt+F4, Ctrl+Shift+Esc, Ctrl+C/V)
    - Обычный текст пропускает в Qt keyPressEvent для идеального ввода на любой раскладке.
    """

    def __init__(
        self,
        target_hwnd_fn: Callable[[], int],
        is_capture_active_fn: Callable[[], bool],
        on_key_event_fn: Callable[[str, int, int, bool], None],
        on_ctrl_c_fn: Optional[Callable[[], None]] = None,
        on_ctrl_v_fn: Optional[Callable[[], None]] = None,
        on_combo_fn: Optional[Callable[[list[str]], None]] = None,
    ):
        self.target_hwnd_fn = target_hwnd_fn
        self.is_capture_active_fn = is_capture_active_fn
        self.on_key_event_fn = on_key_event_fn
        self.on_ctrl_c_fn = on_ctrl_c_fn
        self.on_ctrl_v_fn = on_ctrl_v_fn
        self.on_combo_fn = on_combo_fn

        self._hook = None
        self._thread: Optional[threading.Thread] = None
        self._sender_thread: Optional[threading.Thread] = None
        self._thread_id: int = 0
        self._running = False
        self._ready_event = threading.Event()
        self._c_hook_proc = None  # держим ссылку от GC

        self._event_queue: queue.SimpleQueue = queue.SimpleQueue()

        # Состояние модификаторов и перехваченных клавиш
        self._win_pressed = False
        self._alt_pressed = False
        self._ctrl_pressed = False
        self._shift_pressed = False
        self._alt_sent_remote = False
        self._intercepted_vks: set[int] = set()
        self._swallowed_v = False

    def start(self) -> bool:
        if self._running:
            return True
        self._running = True
        self._ready_event.clear()

        self._sender_thread = threading.Thread(
            target=self._sender_loop, daemon=True, name="QuaDeskKeySender"
        )
        self._sender_thread.start()

        self._thread = threading.Thread(
            target=self._hook_loop, daemon=True, name="QuaDeskKeyHook"
        )
        self._thread.start()
        self._ready_event.wait(timeout=2.0)
        return self._running

    def set_active(self, active: bool) -> None:
        """Динамически включает или полностью снимает системный хук."""
        if not self._running or not self._thread_id:
            return
        msg_id = WM_APP_INSTALL_HOOK if active else WM_APP_REMOVE_HOOK
        user32.PostThreadMessageW(self._thread_id, msg_id, 0, 0)

    def stop(self) -> None:
        self._running = False
        if self._thread_id:
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
        self._event_queue.put(None)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        if self._sender_thread and self._sender_thread.is_alive():
            self._sender_thread.join(timeout=1.0)
        self._thread = None
        self._sender_thread = None
        self._thread_id = 0

    def _reset_modifiers(self) -> None:
        if self._alt_sent_remote:
            self._event_queue.put(("key", "up", VK_MENU, 0, False))
        if self._win_pressed:
            self._event_queue.put(("key", "up", VK_LWIN, 0, True))
        self._win_pressed = False
        self._alt_pressed = False
        self._ctrl_pressed = False
        self._shift_pressed = False
        self._alt_sent_remote = False
        self._intercepted_vks.clear()
        self._swallowed_v = False

    def _sender_loop(self) -> None:
        """Отдельный поток для сетевой отправки клавиш — никогда не тормозит Win32 хук."""
        while self._running:
            item = self._event_queue.get()
            if item is None:
                break
            kind = item[0]
            try:
                if kind == "key":
                    _, action, vk, scan, extended = item
                    self.on_key_event_fn(action, vk, scan, extended)
                elif kind == "combo" and self.on_combo_fn is not None:
                    self.on_combo_fn(item[1])
                elif kind == "ctrl_v" and self.on_ctrl_v_fn is not None:
                    self.on_ctrl_v_fn()
                elif kind == "ctrl_c" and self.on_ctrl_c_fn is not None:
                    self.on_ctrl_c_fn()
            except Exception:
                pass

    def _install_hook_on_thread(self) -> None:
        if self._hook:
            return
        self._reset_modifiers()
        self._hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._c_hook_proc, None, 0)

    def _remove_hook_on_thread(self) -> None:
        if self._hook:
            user32.UnhookWindowsHookEx(self._hook)
            self._hook = None
        self._reset_modifiers()

    def _hook_loop(self) -> None:
        self._thread_id = kernel32.GetCurrentThreadId()

        def _callback(nCode, wParam, lParam):
            try:
                if nCode == HC_ACTION:
                    if self._handle_hook_action(wParam, lParam):
                        return 1  # Запретить локальную обработку Windows
            except Exception:
                pass
            return user32.CallNextHookEx(None, nCode, wParam, lParam)

        self._c_hook_proc = HOOKPROC(_callback)

        # Инициализируем очередь сообщений потока перед сигнализацией готовности
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        self._ready_event.set()

        while self._running:
            b_ret = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if b_ret <= 0:
                break
            if msg.message == WM_APP_INSTALL_HOOK:
                self._install_hook_on_thread()
            elif msg.message == WM_APP_REMOVE_HOOK:
                self._remove_hook_on_thread()
            else:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))

        self._remove_hook_on_thread()

    def _handle_hook_action(self, wParam: int, lParam: int) -> bool:
        # Проверяем, что активное окно — ТОЧНО главное окно QuaDesk Control Center
        hwnd_fore = user32.GetForegroundWindow()
        target_hwnd = self.target_hwnd_fn()
        if not hwnd_fore or not target_hwnd or int(hwnd_fore) != int(target_hwnd):
            self._reset_modifiers()
            return False

        # Проверяем, что активна плитка удаленного ПК в режиме управления и не вводится текст в QLineEdit
        if not self.is_capture_active_fn():
            return False

        kbd = KBDLLHOOKSTRUCT.from_address(lParam)
        vk = int(kbd.vkCode)
        scan = int(kbd.scanCode)
        extended = bool(kbd.flags & 1)

        is_down = wParam in (WM_KEYDOWN, WM_SYSKEYDOWN)
        is_up = wParam in (WM_KEYUP, WM_SYSKEYUP)
        if not is_down and not is_up:
            return False
        action = "down" if is_down else "up"

        # Обновляем состояние модификаторов
        if vk in (VK_LWIN, VK_RWIN):
            self._win_pressed = is_down
        elif vk in (VK_MENU, VK_LMENU, VK_RMENU):
            self._alt_pressed = is_down
            if is_up and self._alt_sent_remote:
                self._alt_sent_remote = False
                self._event_queue.put(("key", "up", VK_MENU, scan, extended))
                return True
        elif vk in (VK_CONTROL, VK_LCONTROL, VK_RCONTROL):
            self._ctrl_pressed = is_down
        elif vk in (VK_SHIFT, VK_LSHIFT, VK_RSHIFT):
            self._shift_pressed = is_down

        # Если ранее перехватили нажатие этой клавиши — перехватываем и её отпускание
        if is_up and vk in self._intercepted_vks:
            self._intercepted_vks.discard(vk)
            self._event_queue.put(("key", "up", vk, scan, extended))
            return True

        # 1. Клавиша Win и ЛЮБЫЕ комбинации с Win (Win, Win+R, Win+E, Win+D, Win+L, Win+Tab...)
        if vk in (VK_LWIN, VK_RWIN) or self._win_pressed:
            if is_down:
                self._intercepted_vks.add(vk)
            self._event_queue.put(("key", action, vk, scan, extended or vk in (VK_LWIN, VK_RWIN)))
            return True

        # 2. Alt+Tab, Alt+Esc, Alt+F4, Alt+Space
        if self._alt_pressed and vk in (VK_TAB, VK_ESCAPE, VK_F4, VK_SPACE):
            if is_down:
                if not self._alt_sent_remote:
                    self._alt_sent_remote = True
                    self._event_queue.put(("key", "down", VK_MENU, 0, False))
                self._intercepted_vks.add(vk)
                self._event_queue.put(("key", "down", vk, scan, extended))
            return True

        # 3. Ctrl+Esc и Ctrl+Shift+Esc (Диспетчер задач)
        if self._ctrl_pressed and vk == VK_ESCAPE:
            if is_down:
                if self._shift_pressed:
                    self._event_queue.put(("combo", ["ctrl", "shift", "escape"]))
                else:
                    self._event_queue.put(("combo", ["ctrl", "escape"]))
            return True

        # 4. Умная вставка Ctrl+V (файлы/папки/текст с локального ПК или другого удалённого ПК)
        plain_ctrl = (
            self._ctrl_pressed
            and not self._alt_pressed
            and not self._shift_pressed
            and not self._win_pressed
        )
        if vk == VK_V:
            if is_down and plain_ctrl and self.on_ctrl_v_fn is not None:
                self._swallowed_v = True
                self._event_queue.put(("ctrl_v",))
                return True
            if is_up and self._swallowed_v:
                self._swallowed_v = False
                return True

        # 5. Ctrl+C (копирование + захват буфера обмена удаленного ПК)
        if vk == VK_C and is_down and plain_ctrl and self.on_ctrl_c_fn is not None:
            self._event_queue.put(("combo", ["ctrl", "c"]))
            self._event_queue.put(("ctrl_c",))
            return True

        # ВСЕ остальные клавиши (набор русского/английского текста, цифры, Enter, Backspace,
        # стрелки, Ctrl+A/S/Z/X и т.д.) пропускаем в Qt keyPressEvent!
        return False
