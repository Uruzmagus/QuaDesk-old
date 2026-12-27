# -*- coding: utf-8 -*-
"""
Клиентский агент QuaDesk Client для Windows 7 (x86/x64) и выше.
Использует встроенный tkinter + pystray вместо PyQt6, чтобы стабильно работать
на любых версиях Windows 7 (включая 32-битные и без новых драйверов OpenGL).
"""

from __future__ import annotations

import os
import queue
import sys
import tempfile
import threading
import tkinter as tk
import winreg
from pathlib import Path
from tkinter import filedialog, messagebox
from typing import Optional

from src.common.lang import tr
from src.client.controller import LOGIN_TEXT, AgentController, change_password, login_state, service_installed
from src.common import auth
from src.common.config import APP_VERSION, DEFAULT_PORT
from src.common.icon_gen import create_brand_image
from src.common.tailscale import get_local_tailscale_info

AUTORUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTORUN_NAME = "QuaDeskClientAgent"


def is_autorun_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTORUN_KEY, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, AUTORUN_NAME)
            return bool(val)
    except Exception:
        return False


def set_autorun_enabled(enable: bool) -> None:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTORUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enable:
                exe_path = sys.executable
                if getattr(sys, "frozen", False):
                    cmd = f'"{exe_path}" --minimized'
                else:
                    script = str(Path(__file__).with_name("main_win7.py"))
                    cmd = f'"{exe_path}" "{script}" --minimized'
                winreg.SetValueEx(key, AUTORUN_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, AUTORUN_NAME)
                except FileNotFoundError:
                    pass
    except Exception:
        pass


class QuaDeskClientWin7App:
    """Оконное + трей приложение агента QuaDesk на tkinter + pystray (совместимо с Win7)."""

    BG = "#0D1117"
    CARD = "#161B22"
    BORDER = "#30363D"
    TEXT = "#E6EDF3"
    MUTED = "#8B949E"
    ACCENT = "#58A6FF"
    GREEN_BG = "#122D1F"
    GREEN_FG = "#3FB950"
    BLUE_BG = "#0D2D48"
    BTN_BG = "#21262D"
    DANGER_BG = "#B62324"

    def __init__(self, start_minimized: bool = False):
        self.root = tk.Tk()
        self.root.title(f"QuaDesk Client Agent Win7 v{APP_VERSION}")
        self.root.geometry("640x590")
        self.root.minsize(560, 480)
        self.root.configure(bg=self.BG)

        self._temp_ico: Optional[Path] = None
        self._apply_window_icon()

        self._ui_queue: queue.Queue = queue.Queue()
        self._tray_icon = None
        self._tray_available = False
        self._closing = False

        self.controller = AgentController(
            lambda m: self._ui_queue.put(("log", m)), lambda c: self._ui_queue.put(("status", c)))

        self._build_ui()
        self._setup_tray()
        self.root.protocol("WM_DELETE_WINDOW", self._on_window_close)

        self.controller.start()
        self.root.after(100, self._poll_queue)
        self.root.after(1500, self._refresh_network_info)

        if start_minimized and self._tray_available:
            self.root.withdraw()

    @property
    def server(self):
        return self.controller.server

    def _apply_window_icon(self) -> None:
        try:
            img = create_brand_image(variant="client", size=64)
            fd, tmp_name = tempfile.mkstemp(suffix=".ico", prefix="quadesk_win7_")
            os.close(fd)
            self._temp_ico = Path(tmp_name)
            img.save(self._temp_ico, format="ICO", sizes=[(64, 64), (32, 32), (16, 16)])
            self.root.iconbitmap(str(self._temp_ico))
        except Exception:
            pass

    def _build_ui(self) -> None:
        container = tk.Frame(self.root, bg=self.BG)
        container.pack(fill=tk.BOTH, expand=True, padx=16, pady=14)

        # Карточка заголовка
        header = tk.Frame(container, bg=self.CARD, highlightbackground=self.BORDER, highlightthickness=1)
        header.pack(fill=tk.X, pady=(0, 10))

        h_left = tk.Frame(header, bg=self.CARD)
        h_left.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=14, pady=12)

        tk.Label(
            h_left,
            text=tr("QuaDesk — Клиентский агент (Win7)"),
            bg=self.CARD,
            fg="#FFFFFF",
            font=("Segoe UI", 13, "bold"),
            anchor="w",
        ).pack(fill=tk.X)

        self.subtitle_var = tk.StringVar(
            value=tr("Компьютер: {0}   •   IP: {1}:{2}").format(self.server.hostname, self.server.tailscale_ip, DEFAULT_PORT)
        )
        tk.Label(
            h_left,
            textvariable=self.subtitle_var,
            bg=self.CARD,
            fg=self.ACCENT,
            font=("Segoe UI", 10, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(3, 0))

        self.badge_lbl = tk.Label(
            header,
            text=tr("● Ожидание подключений"),
            bg=self.GREEN_BG,
            fg=self.GREEN_FG,
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=6,
            relief=tk.SOLID,
            bd=1,
        )
        self.badge_lbl.pack(side=tk.RIGHT, padx=14, pady=12)

        # Настройки
        settings = tk.Frame(container, bg=self.CARD, highlightbackground=self.BORDER, highlightthickness=1)
        settings.pack(fill=tk.X, pady=(0, 10))

        s_inner = tk.Frame(settings, bg=self.CARD)
        s_inner.pack(fill=tk.X, padx=14, pady=10)

        self.var_control = tk.BooleanVar(value=self.server.allow_control)
        self.var_clipboard = tk.BooleanVar(value=self.server.auto_clipboard_on_receive)
        self.var_web = tk.BooleanVar(value=bool(self.server.setting("web_enabled")))
        self.var_lan = tk.BooleanVar(value=bool(self.server.setting("admin_from_lan")))
        self.var_autorun = tk.BooleanVar(value=is_autorun_enabled())

        for var, text, cmd in [
            (
                self.var_control,
                tr("Разрешить удаленное управление мышью и клавиатурой"),
                self._on_toggle_control,
            ),
            (
                self.var_clipboard,
                tr("Автоматически помещать принятые файлы в буфер обмена (Ctrl+V)"),
                self._on_toggle_clipboard,
            ),
            (
                self.var_autorun,
                tr("Запускать агент автоматически при входе в Windows"),
                self._on_toggle_autorun,
            ),
            (
                self.var_web,
                tr("Пульт с телефона через браузер (только в сети Tailscale)"),
                lambda: self.server.set_setting("web_enabled", bool(self.var_web.get())),
            ),
            (
                self.var_lan,
                tr("Разрешить команды и обновления из локальной сети"),
                lambda: self.server.set_setting("admin_from_lan", bool(self.var_lan.get())),
            ),
        ]:
            chk = tk.Checkbutton(
                s_inner,
                text=text,
                variable=var,
                command=cmd,
                bg=self.CARD,
                fg=self.TEXT,
                selectcolor=self.BG,
                activebackground=self.CARD,
                activeforeground=self.TEXT,
                font=("Segoe UI", 9),
                anchor="w",
                highlightthickness=0,
            )
            chk.pack(fill=tk.X, pady=2)

        login_row = tk.Frame(s_inner, bg=self.CARD)
        login_row.pack(fill=tk.X, pady=(6, 0))
        self.login_var = tk.StringVar()
        self.login_lbl = tk.Label(login_row, textvariable=self.login_var, bg=self.CARD, font=("Segoe UI", 9, "bold"))
        self.login_lbl.pack(side=tk.LEFT)
        self._make_button(login_row, tr("Пароль…"), self._change_password).pack(side=tk.RIGHT)

        folder_row = tk.Frame(s_inner, bg=self.CARD)
        folder_row.pack(fill=tk.X, pady=(8, 2))

        tk.Label(
            folder_row,
            text=tr("Папка приема:"),
            bg=self.CARD,
            fg=self.MUTED,
            font=("Segoe UI", 9),
        ).pack(side=tk.LEFT, padx=(0, 6))

        self.folder_var = tk.StringVar(value=self.server.incoming_dir)
        self.folder_entry = tk.Entry(
            folder_row,
            textvariable=self.folder_var,
            state="readonly",
            readonlybackground="#090D11",
            fg=self.TEXT,
            relief=tk.FLAT,
            highlightbackground=self.BORDER,
            highlightthickness=1,
            font=("Segoe UI", 9),
        )
        self.folder_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6), ipady=3)

        self._make_button(folder_row, tr("Изменить..."), self._choose_folder).pack(side=tk.LEFT, padx=(0, 4))
        self._make_button(folder_row, tr("Открыть"), self._open_incoming_dir).pack(side=tk.LEFT)

        # Журнал событий
        tk.Label(
            container,
            text=tr("Журнал подключений и передачи файлов:"),
            bg=self.BG,
            fg=self.MUTED,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 4))

        log_frame = tk.Frame(container, bg="#090D11", highlightbackground=self.BORDER, highlightthickness=1)
        log_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

        scrollbar = tk.Scrollbar(log_frame)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self.log_text = tk.Text(
            log_frame,
            bg="#090D11",
            fg="#C9D1D9",
            font=("Consolas", 9),
            relief=tk.FLAT,
            wrap=tk.WORD,
            state=tk.DISABLED,
            yscrollcommand=scrollbar.set,
            padx=8,
            pady=6,
        )
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.config(command=self.log_text.yview)

        # Нижние кнопки
        bottom = tk.Frame(container, bg=self.BG)
        bottom.pack(fill=tk.X)

        self._make_button(bottom, tr("Скопировать IP"), self._copy_ip).pack(side=tk.LEFT)
        self._make_button(bottom, tr("Остановить и выйти"), self._quit_app, bg=self.DANGER_BG).pack(side=tk.RIGHT)
        self._make_button(bottom, tr("Свернуть в трей"), self._hide_to_tray).pack(side=tk.RIGHT, padx=(0, 8))

    def _make_button(self, parent, text: str, command, bg: Optional[str] = None) -> tk.Button:
        btn_bg = bg or self.BTN_BG
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=btn_bg,
            fg="#FFFFFF",
            activebackground="#30363D",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            highlightbackground=self.BORDER,
            highlightthickness=1,
            font=("Segoe UI", 9, "bold"),
            padx=10,
            pady=4,
            cursor="hand2",
        )

    def _setup_tray(self) -> None:
        try:
            import pystray

            img = create_brand_image(variant="client", size=64)
            menu = pystray.Menu(
                pystray.MenuItem(
                    tr("Открыть окно агента"),
                    lambda icon, item: self.root.after(0, self._restore_from_tray),
                    default=True,
                ),
                pystray.MenuItem(
                    tr("Открыть папку входящих файлов"),
                    lambda icon, item: self.root.after(0, self._open_incoming_dir),
                ),
                pystray.Menu.SEPARATOR,
                pystray.MenuItem(
                    tr("Полный выход"),
                    lambda icon, item: self.root.after(0, self._quit_app),
                ),
            )
            self._tray_icon = pystray.Icon(
                "QuaDeskClientWin7",
                img,
                f"QuaDesk Client Win7 ({self.server.hostname})",
                menu,
            )
            self._tray_available = True
            threading.Thread(target=self._tray_icon.run, daemon=True).start()
        except Exception:
            self._tray_available = False

    def _poll_queue(self) -> None:
        if self._closing:
            return
        try:
            while True:
                kind, payload = self._ui_queue.get_nowait()
                if kind == "log":
                    self._append_log(str(payload))
                elif kind == "status":
                    self._update_session_count(int(payload))
        except queue.Empty:
            pass
        self.root.after(100, self._poll_queue)

    def _append_log(self, line: str) -> None:
        self.log_text.configure(state=tk.NORMAL)
        self.log_text.insert(tk.END, line + "\n")
        self.log_text.see(tk.END)
        self.log_text.configure(state=tk.DISABLED)

    def _update_session_count(self, count: int) -> None:
        if count > 0:
            self.badge_lbl.configure(
                text=tr("● Активно подключений: {0}").format(count),
                bg=self.BLUE_BG,
                fg=self.ACCENT,
            )
        else:
            self.badge_lbl.configure(
                text=tr("● Ожидание подключений"),
                bg=self.GREEN_BG,
                fg=self.GREEN_FG,
            )

    def _refresh_network_info(self) -> None:
        if self._closing:
            return

        def _worker():
            h, ip = get_local_tailscale_info()
            server = self.server
            server.hostname, server.tailscale_ip = h, ip
            state = login_state()
            if not self._closing:
                try:
                    self.root.after(
                        0,
                        lambda: self.subtitle_var.set(tr("Компьютер: {0}   •   IP: {1}:{2}").format(h, ip, DEFAULT_PORT)),
                    )
                    self.root.after(0, lambda: self._show_login(state))
                except Exception:
                    pass

        threading.Thread(target=_worker, daemon=True).start()
        self.root.after(8000, self._refresh_network_info)

    def _show_login(self, state: str) -> None:
        self.login_var.set(LOGIN_TEXT[state])
        self.login_lbl.configure(fg=self.GREEN_FG if state == "password" else "#D29922")

    def _change_password(self) -> None:
        def work():
            change_password()
            state = login_state()
            if not self._closing:
                self.root.after(0, lambda: self._show_login(state))

        threading.Thread(target=work, daemon=True).start()

    def _on_toggle_control(self) -> None:
        checked = bool(self.var_control.get())
        self.server.allow_control = checked
        state = tr("разрешено") if checked else tr("заблокировано (только просмотр)")
        self.server.log(tr("Удаленное управление мышью и клавиатурой: {0}").format(state))

    def _on_toggle_clipboard(self) -> None:
        self.server.auto_clipboard_on_receive = bool(self.var_clipboard.get())

    def _on_toggle_autorun(self) -> None:
        set_autorun_enabled(bool(self.var_autorun.get()))

    def _choose_folder(self) -> None:
        folder = filedialog.askdirectory(
            parent=self.root,
            initialdir=self.server.incoming_dir,
            title=tr("Выберите папку для входящих файлов"),
        )
        if folder:
            self.server.incoming_dir = folder
            self.folder_var.set(folder)
            self.server.log(tr("Папка приема по умолчанию изменена на: {0}").format(folder))

    def _open_incoming_dir(self) -> None:
        try:
            os.startfile(self.server.incoming_dir)
        except Exception:
            pass

    def _copy_ip(self) -> None:
        try:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.server.tailscale_ip)
            self.root.update()
            self.server.log(tr("IP-адрес {0} скопирован в буфер обмена").format(self.server.tailscale_ip))
        except Exception:
            pass

    def _hide_to_tray(self) -> None:
        if self._tray_available:
            self.root.withdraw()
        else:
            self.root.iconify()

    def _restore_from_tray(self) -> None:
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    def _on_window_close(self) -> None:
        if self._tray_available:
            self.root.withdraw()
        else:
            if messagebox.askyesno(tr("Выход"), tr("Остановить агент QuaDesk и выйти?")):
                self._quit_app()

    def _quit_app(self) -> None:
        if self._closing:
            return
        self._closing = True
        try:
            if self._tray_icon is not None:
                self._tray_icon.stop()
        except Exception:
            pass
        if not self.controller.quit():
            messagebox.showinfo("QuaDesk", tr("Служба QuaDesk продолжает работать: чтобы остановить её, нужны права администратора."))
        if self._temp_ico and self._temp_ico.exists():
            try:
                self._temp_ico.unlink()
            except Exception:
                pass
        try:
            self.root.destroy()
        except Exception:
            pass

    def run(self) -> None:
        self.root.mainloop()


class PasswordWindow:
    """Отдельное окно с правами администратора, см. controller.change_password."""

    def __init__(self) -> None:
        app = QuaDeskClientWin7App
        self.saved = False
        self.root = root = tk.Tk()
        root.title(tr("QuaDesk: пароль"))
        root.configure(bg=app.BG, padx=18, pady=16)
        root.resizable(False, False)
        label = dict(bg=app.BG, fg=app.TEXT, font=("Segoe UI", 9), anchor="w", justify=tk.LEFT, wraplength=360)
        tk.Label(root, text=tr("Этот пароль спросит QuaDesk при подключении к этому компьютеру."), **label).pack(fill=tk.X)
        self.edits = []
        for hint in (tr("Новый пароль, не короче %d символов") % auth.MIN_LENGTH, tr("Ещё раз")):
            tk.Label(root, text=hint, **label).pack(fill=tk.X, pady=(8, 0))
            edit = tk.Entry(root, show="•", width=48)
            edit.pack(fill=tk.X)
            self.edits.append(edit)
        self.no_password = tk.BooleanVar()
        tk.Checkbutton(root, text=tr("Без пароля: пускать всех, кто видит этот ПК в сети"), variable=self.no_password,
                       bg=app.BG, fg=app.TEXT, selectcolor=app.BG, activebackground=app.BG,
                       activeforeground=app.TEXT, font=("Segoe UI", 9), anchor="w").pack(fill=tk.X, pady=8)
        self.note = tk.Label(root, bg=app.BG, fg="#F85149", font=("Segoe UI", 9))
        self.note.pack(fill=tk.X)
        tk.Button(root, text=tr("Сохранить"), command=self._save, bg="#238636", fg="#FFFFFF", relief=tk.FLAT,
                  font=("Segoe UI", 10, "bold"), pady=5).pack(fill=tk.X)
        self.edits[0].focus_set()

    def _save(self) -> None:
        password = ""
        if not self.no_password.get():
            password = self.edits[0].get()
            if len(password) < auth.MIN_LENGTH:
                self.note.configure(text=tr("Пароль слишком короткий"))
                return
            if password != self.edits[1].get():
                self.note.configure(text=tr("Пароли не совпадают"))
                return
        try:
            auth.save_password(password, for_user=not service_installed())
        except OSError as e:
            self.note.configure(text=tr("Не удалось сохранить: %s") % e)
            return
        self.saved = True
        self.root.destroy()


def password_main() -> None:
    window = PasswordWindow()
    window.root.mainloop()
    sys.exit(0 if window.saved else 1)


def main() -> None:
    from src.common.single_instance import acquire_single_instance

    start_min = "--minimized" in sys.argv
    mutex = acquire_single_instance(
        "Local\\QuaDeskClientAgent_SingleInstance",
        window_title_substring="" if start_min else "QuaDesk Client Agent",
    )
    if mutex is None:
        sys.exit(0)

    app = QuaDeskClientWin7App(start_minimized=start_min)
    app._single_instance_mutex = mutex
    app.run()


if __name__ == "__main__":
    main()
