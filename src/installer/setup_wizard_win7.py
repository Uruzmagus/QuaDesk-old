# -*- coding: utf-8 -*-
"""
Облегчённый мастер установки QuaDesk Client для Windows 7 (x86/x64) на встроенном tkinter.
Не зависит от PyQt6/Qt6, работает на чистой Windows 7 SP1.
"""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import winreg
import zipfile
from pathlib import Path
from tkinter import filedialog, messagebox
from tkinter import ttk
from typing import Optional

from src.common.lang import tr
from src.common.config import APP_VERSION, SERVICE_NAME, get_desktop_path
from src.common import auth
from src.common.icon_gen import create_brand_image
from src.common.tailscale_setup import installed_exe, read_state, steps
from src.installer.legacy import password_from_args, remove_old_agent
from src.installer.network_page_tk import NetworkFrame


def get_resource_path(rel_path: str) -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS) / rel_path
    return Path(__file__).resolve().parent / rel_path


def load_installer_meta() -> dict:
    meta_path = get_resource_path("installer_meta.json")
    if meta_path.exists():
        try:
            return json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "mode": "client",
        "title": "QuaDesk Client Agent (Win7)",
        "exe_name": "QuaDeskClient-Win7.exe",
        "folder_name": "QuaDesk Client Win7",
        "shortcut_name": "QuaDesk Client Agent (Win7)",
        "default_autorun": True,
    }


def unpack(archive: Path, target: Path) -> None:
    """Файлы только что закрытой программы Windows освобождает не сразу, поэтому пробуем несколько раз."""
    for attempt in range(10):
        try:
            with zipfile.ZipFile(str(archive), "r") as zf:
                zf.extractall(str(target))
            return
        except PermissionError:
            if attempt == 9:
                raise
            time.sleep(1)


def create_windows_shortcut(target_exe: Path, shortcut_path: Path, description: str, icon_path: Path) -> None:
    """Создает ярлык Windows (.lnk) через WScript.Shell COM."""
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        try:
            shell = win32com.client.Dispatch("WScript.Shell")
            shortcut = shell.CreateShortCut(str(shortcut_path))
            shortcut.Targetpath = str(target_exe)
            shortcut.WorkingDirectory = str(target_exe.parent)
            shortcut.Description = description
            if icon_path.exists():
                shortcut.IconLocation = str(icon_path)
            shortcut.save()
        finally:
            pythoncom.CoUninitialize()
    except Exception:
        pass


class SetupWizardWin7App:
    BG = "#0D1117"
    CARD = "#161B22"
    BORDER = "#30363D"
    TEXT = "#E6EDF3"
    MUTED = "#8B949E"
    BTN_BG = "#21262D"
    PRIMARY_BG = "#238636"

    def __init__(self) -> None:
        self.meta = load_installer_meta()
        self.mode = self.meta.get("mode", "client")
        self.app_title = self.meta.get("title", "QuaDesk Client Agent (Win7)")
        self.exe_name = self.meta.get("exe_name", "QuaDeskClient-Win7.exe")
        self.folder_name = self.meta.get("folder_name", "QuaDesk Client Win7")
        self.shortcut_name = self.meta.get("shortcut_name", self.app_title)

        self.root = tk.Tk()
        self.root.title(tr("Установка — {0} v{1}").format(self.app_title, APP_VERSION))
        self.root.geometry("620x650")
        self.root.minsize(580, 620)
        self.root.resizable(True, True)
        self.root.configure(bg=self.BG)

        self.root.bind("<Return>", lambda _e: self._start_install())
        self.root.bind("<Escape>", lambda _e: self._on_close())

        self._temp_ico: Optional[Path] = None
        try:
            img = create_brand_image(variant="installer", size=64)
            fd, tmp_name = tempfile.mkstemp(suffix=".ico", prefix="tg_setup_win7_")
            os.close(fd)
            self._temp_ico = Path(tmp_name)
            img.save(self._temp_ico, format="ICO", sizes=[(64, 64), (32, 32), (16, 16)])
            self.root.iconbitmap(str(self._temp_ico))
        except Exception:
            pass

        self._ui_queue: queue.Queue = queue.Queue()
        self._installing = False
        self.network_state: dict = {}
        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(100, self._poll_queue)

        if "--silent" in sys.argv:
            self.root.after(150, self._start_install)

    def _build_ui(self) -> None:
        root_frame = self.root_frame = tk.Frame(self.root, bg=self.BG)
        root_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=18)

        # Нижние кнопки (пакуем с side=BOTTOM ПЕРВЫМИ, чтобы они ВСЕГДА были видны и прижаты к низу)
        btn_row = tk.Frame(root_frame, bg=self.BG)
        btn_row.pack(side=tk.BOTTOM, fill=tk.X, pady=(12, 0))

        self.btn_install = tk.Button(
            btn_row,
            text=tr("🚀 Установить"),
            command=self._start_install,
            bg=self.PRIMARY_BG,
            fg="#FFFFFF",
            activebackground="#2EA043",
            activeforeground="#FFFFFF",
            relief=tk.FLAT,
            font=("Segoe UI", 10, "bold"),
            padx=18,
            pady=6,
            cursor="hand2",
        )
        self.btn_install.pack(side=tk.RIGHT)

        self.btn_cancel = tk.Button(
            btn_row,
            text=tr("Отмена"),
            command=self._on_close,
            bg=self.BTN_BG,
            fg=self.TEXT,
            activebackground="#30363D",
            activeforeground=self.TEXT,
            relief=tk.FLAT,
            highlightbackground=self.BORDER,
            highlightthickness=1,
            font=("Segoe UI", 9, "bold"),
            padx=14,
            pady=6,
            cursor="hand2",
        )
        self.btn_cancel.pack(side=tk.RIGHT, padx=(0, 8))

        banner = tk.Frame(root_frame, bg=self.CARD, highlightbackground=self.BORDER, highlightthickness=1)
        banner.pack(fill=tk.X, pady=(0, 12))

        b_inner = tk.Frame(banner, bg=self.CARD)
        b_inner.pack(fill=tk.X, padx=16, pady=14)

        tk.Label(
            b_inner,
            text=tr("Мастер установки {0}").format(self.app_title),
            bg=self.CARD,
            fg="#FFFFFF",
            font=("Segoe UI", 13, "bold"),
            anchor="w",
        ).pack(fill=tk.X)

        tk.Label(
            b_inner,
            text=tr("{0}\nВерсия: {1} (Windows 7 / 8 / 10 / 11)").format(tr("Агент для компьютеров, которыми управляют"), APP_VERSION),
            bg=self.CARD,
            fg=self.MUTED,
            font=("Segoe UI", 9),
            justify=tk.LEFT,
            anchor="w",
        ).pack(fill=tk.X, pady=(4, 0))

        dir_card = tk.Frame(root_frame, bg=self.CARD, highlightbackground=self.BORDER, highlightthickness=1)
        dir_card.pack(fill=tk.X, pady=(0, 14))

        d_inner = tk.Frame(dir_card, bg=self.CARD)
        d_inner.pack(fill=tk.X, padx=16, pady=14)

        tk.Label(
            d_inner,
            text=tr("Папка установки:"),
            bg=self.CARD,
            fg=self.TEXT,
            font=("Segoe UI", 9, "bold"),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))

        default_base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        default_dir = str(Path(default_base) / "Programs" / self.folder_name)
        if self.mode == "client":
            # Службе нельзя работать из папки, куда может писать любая программа
            default_dir = str(Path(os.environ.get("ProgramW6432") or os.environ["ProgramFiles"]) / self.folder_name)

        dir_row = tk.Frame(d_inner, bg=self.CARD)
        dir_row.pack(fill=tk.X, pady=(0, 10))

        self.dir_var = tk.StringVar(value=default_dir)
        self.dir_entry = tk.Entry(
            dir_row,
            textvariable=self.dir_var,
            bg="#0D1117",
            fg=self.TEXT,
            insertbackground=self.TEXT,
            relief=tk.FLAT,
            highlightbackground=self.BORDER,
            highlightthickness=1,
            font=("Segoe UI", 9),
        )
        self.dir_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8), ipady=4)

        self.btn_browse = tk.Button(
            dir_row,
            text=tr("Обзор..."),
            command=self._browse_dir,
            bg=self.BTN_BG,
            fg=self.TEXT,
            activebackground="#30363D",
            activeforeground=self.TEXT,
            relief=tk.FLAT,
            highlightbackground=self.BORDER,
            highlightthickness=1,
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=4,
            cursor="hand2",
        )
        self.btn_browse.pack(side=tk.RIGHT)

        self.var_desktop = tk.BooleanVar(value=True)
        self.var_startmenu = tk.BooleanVar(value=True)
        self.var_autorun = tk.BooleanVar(value=bool(self.meta.get("default_autorun", True)))
        self.var_launch = tk.BooleanVar(value=True)

        self.var_tailscale = tk.BooleanVar(value=True)
        missing = [] if installed_exe() else [
            (self.var_tailscale, tr("Установить Tailscale: без него ПК не увидят друг друга (не найден)"))]
        for var, label in missing + [
            (self.var_desktop, tr("Создать ярлык на Рабочем столе")),
            (self.var_startmenu, tr("Создать ярлык в меню «Пуск»")),
            (self.var_autorun, tr("Работать как служба: доступ сразу после включения ПК, экран входа и UAC")),
            (self.var_launch, tr("Запустить {0} сразу после установки").format(self.app_title)),
        ]:
            tk.Checkbutton(
                d_inner,
                text=label,
                variable=var,
                bg=self.CARD,
                fg=self.TEXT,
                selectcolor=self.BG,
                activebackground=self.CARD,
                activeforeground=self.TEXT,
                font=("Segoe UI", 9),
                anchor="w",
                highlightthickness=0,
            ).pack(fill=tk.X, pady=2)

        self._build_password(root_frame)

        self.status_var = tk.StringVar(value=tr("Нажмите «Установить», чтобы начать установку."))
        tk.Label(
            root_frame,
            textvariable=self.status_var,
            bg=self.BG,
            fg=self.MUTED,
            font=("Segoe UI", 9),
            anchor="w",
        ).pack(fill=tk.X, pady=(0, 6))

        self.progress = ttk.Progressbar(root_frame, mode="determinate", maximum=100)
        self.progress.pack(fill=tk.X, pady=(0, 14))

    def _build_password(self, parent) -> None:
        self.has_password = auth.is_configured()
        card = tk.Frame(parent, bg=self.CARD, highlightbackground=self.BORDER, highlightthickness=1)
        card.pack(fill=tk.X, pady=(0, 12))
        inner = tk.Frame(card, bg=self.CARD)
        inner.pack(fill=tk.X, padx=16, pady=10)
        hint = tr("пустой - не менять") if self.has_password else tr("не короче %d символов") % auth.MIN_LENGTH
        tk.Label(inner, text=tr("Пароль для подключения к этому ПК (%s) и ещё раз:") % hint, bg=self.CARD, fg=self.TEXT,
                 font=("Segoe UI", 9, "bold"), anchor="w").pack(fill=tk.X)
        row = tk.Frame(inner, bg=self.CARD)
        row.pack(fill=tk.X, pady=6)
        self.pass_edits = []
        for _ in range(2):
            edit = tk.Entry(row, show="•", bg="#0D1117", fg=self.TEXT, insertbackground=self.TEXT, relief=tk.FLAT,
                            highlightbackground=self.BORDER, highlightthickness=1)
            edit.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 6), ipady=3)
            self.pass_edits.append(edit)
        self.var_open = tk.BooleanVar(value=False)
        tk.Checkbutton(inner, text=tr("Без пароля: пускать всех, кто видит этот ПК в сети"), variable=self.var_open,
                       bg=self.CARD, fg=self.TEXT, selectcolor=self.BG, activebackground=self.CARD,
                       activeforeground=self.TEXT, font=("Segoe UI", 9), anchor="w",
                       highlightthickness=0).pack(fill=tk.X)

    def _chosen_password(self):
        """(пароль, ошибка). Пароль None - оставить прежний, "" - вход без пароля."""
        if "--silent" in sys.argv:
            password = password_from_args(sys.argv[1:])
            if password is None and not self.has_password:
                return None, tr("Для тихой установки нужен параметр --password=... или --no-password")
            if password and len(password) < auth.MIN_LENGTH:
                return None, tr("Пароль слишком короткий")
            return password, ""
        if self.var_open.get():
            return "", ""
        password = self.pass_edits[0].get()
        if not password and self.has_password:
            return None, ""
        if len(password) < auth.MIN_LENGTH:
            return None, tr("Придумайте пароль не короче %d символов") % auth.MIN_LENGTH
        return password, "" if password == self.pass_edits[1].get() else tr("Пароли не совпадают")

    def _browse_dir(self) -> None:
        chosen = filedialog.askdirectory(
            parent=self.root,
            initialdir=self.dir_var.get(),
            title=tr("Выберите папку для установки"),
        )
        if chosen:
            self.dir_var.set(str(Path(chosen) / self.folder_name))

    def _start_install(self) -> None:
        if self._installing:
            return
        self.password, problem = self._chosen_password()
        if problem:
            if "--silent" in sys.argv:
                os._exit(2)
            self.status_var.set(problem)
            return
        target_dir = Path(self.dir_var.get().strip())
        self._installing = True
        self.btn_install.configure(state=tk.DISABLED)
        self.dir_entry.configure(state=tk.DISABLED)
        self.btn_browse.configure(state=tk.DISABLED)

        threading.Thread(
            target=self._install_worker,
            args=(
                target_dir,
                bool(self.var_desktop.get()),
                bool(self.var_startmenu.get()),
                bool(self.var_autorun.get()),
            ),
            daemon=True,
        ).start()

    def _install_worker(
        self,
        target_dir: Path,
        make_desktop: bool,
        make_start: bool,
        make_autorun: bool,
    ) -> None:
        try:
            self._ui_queue.put(("progress", (10, tr("Создание директории установки..."))))
            target_dir.mkdir(parents=True, exist_ok=True)

            creation_flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            remove_old_agent()
            subprocess.run(["sc", "stop", SERVICE_NAME], capture_output=True, creationflags=creation_flags)
            for proc_img in (self.exe_name, "QuaDeskClient.exe"):
                try:
                    subprocess.run(
                        ["taskkill", "/F", "/IM", proc_img],
                        capture_output=True,
                        creationflags=creation_flags,
                    )
                except Exception:
                    pass

            payload_zip = get_resource_path("payload.zip")
            if not payload_zip.exists():
                self._ui_queue.put(
                    ("finished", (False, tr("Архив программы payload.zip не найден внутри установщика."), ""))
                )
                return

            self._ui_queue.put(("progress", (35, tr("Распаковка файлов {0}...").format(self.app_title))))
            unpack(payload_zip, target_dir)

            target_exe = target_dir / self.exe_name
            icon_file = target_dir / f"quadesk_{self.mode}.ico"

            self._ui_queue.put(("progress", (65, tr("Создание ярлыков Windows..."))))
            if make_desktop:
                desktop_lnk = get_desktop_path() / f"{self.shortcut_name}.lnk"
                create_windows_shortcut(target_exe, desktop_lnk, self.app_title, icon_file)

            if make_start:
                appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
                start_dir = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "QuaDesk"
                start_dir.mkdir(parents=True, exist_ok=True)
                start_lnk = start_dir / f"{self.shortcut_name}.lnk"
                create_windows_shortcut(target_exe, start_lnk, self.app_title, icon_file)

            self._ui_queue.put(("progress", (80, tr("Настройка параметров автозапуска и брандмауэра..."))))
            run_key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
            reg_val_name = "QuaDeskClientAgent"
            elevated_task_ok = False
            try:
                if make_autorun:
                    res_task = subprocess.run(
                        [
                            "schtasks",
                            "/Create",
                            "/TN",
                            "QuaDeskClientAgent",
                            "/TR",
                            f'"{target_exe}" --minimized',
                            "/SC",
                            "ONLOGON",
                            "/RL",
                            "HIGHEST",
                            "/F",
                        ],
                        capture_output=True,
                        creationflags=creation_flags,
                    )
                    elevated_task_ok = (res_task.returncode == 0)
                else:
                    subprocess.run(
                        ["schtasks", "/Delete", "/TN", "QuaDeskClientAgent", "/F"],
                        capture_output=True,
                        creationflags=creation_flags,
                    )
            except Exception:
                pass

            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key_path, 0, winreg.KEY_SET_VALUE) as key:
                    if make_autorun and not elevated_task_ok:
                        winreg.SetValueEx(key, reg_val_name, 0, winreg.REG_SZ, f'"{target_exe}" --minimized')
                    else:
                        try:
                            winreg.DeleteValue(key, reg_val_name)
                        except FileNotFoundError:
                            pass
            except Exception:
                pass

            uninst_cmd = target_dir / "Uninstall.cmd"
            # Только латиница: кириллицу в UTF-8 cmd читает со сбоями
            lines = [
                "@echo off",
                "net session >nul 2>&1 || (powershell -NoProfile -Command \"Start-Process -Verb RunAs "
                "-FilePath '%~f0'\" & exit /b)",
                f'taskkill /F /IM "{self.exe_name}" >nul 2>&1',
            ]
            if self.mode == "client":
                lines.append(f'"%~dp0{self.exe_name}" --uninstall-service')
                lines.append('schtasks /Delete /TN "QuaDeskClientAgent" /F >nul 2>&1')
            lines += [
                f'reg delete "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run" /v "{reg_val_name}" /f >nul 2>&1',
                "powershell -NoProfile -Command \"Remove-Item -ErrorAction SilentlyContinue -LiteralPath "
                f"(Join-Path ([Environment]::GetFolderPath('Desktop')) '{self.shortcut_name}.lnk')\"",
                f"echo {self.app_title}: removed. You can delete this folder now.",
                "pause",
            ]
            uninst_cmd.write_bytes("\r\n".join(lines + [""]).encode("ascii"))

            if self.mode == "client":
                self._ui_queue.put(("progress", (90, tr("Настройка службы и брандмауэра..."))))
                if self.password is not None:
                    auth.save_password(self.password, for_user=not make_autorun)
                res = subprocess.run([str(target_exe), "--install-service" if make_autorun else "--disable-service"], timeout=60,
                                     creationflags=0x08000000)
                if res.returncode != 0:
                    raise RuntimeError(tr("Не удалось установить службу QuaDesk (код %d)") % res.returncode)

            self.network_state = read_state()
            self._ui_queue.put(("progress", (100, tr("Установка успешно завершена!"))))
            self._ui_queue.put(
                ("finished", (True, tr("{0} успешно установлен в:\n{1}").format(self.app_title, target_dir), str(target_exe)))
            )
        except Exception as e:
            self._ui_queue.put(("finished", (False, tr("Ошибка при установке: {0}").format(e), "")))

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, data = self._ui_queue.get_nowait()
                if kind == "progress":
                    val, text = data
                    self.progress["value"] = val
                    self.status_var.set(text)
                elif kind == "finished":
                    ok, msg, exe_path = data
                    self._on_finished(ok, msg, exe_path)
        except queue.Empty:
            pass
        self.root.after(100, self._poll_queue)

    def _show_network(self) -> bool:
        """Шаги настройки Tailscale вместо формы; False - на этом ПК всё уже настроено."""
        state = self.network_state
        if not state or all(s["done"] for s in steps(state, self.mode)):
            return False
        self._installing = True  # Enter больше не запускает установку
        self.root_frame.pack_forget()
        NetworkFrame(self.root, self.mode, state, self._on_close,
                     auto_install=bool(self.var_tailscale.get())).pack(fill=tk.BOTH, expand=True, padx=20, pady=16)
        return True

    def _on_finished(self, ok: bool, msg: str, exe_path: str) -> None:
        self._installing = False
        if "--silent" in sys.argv:
            if ok and exe_path:
                subprocess.Popen([exe_path, "--minimized"], cwd=str(Path(exe_path).parent))
            os._exit(0 if ok else 1)
        if not ok:
            self.btn_install.configure(state=tk.NORMAL)
            self.dir_entry.configure(state=tk.NORMAL)
            self.btn_browse.configure(state=tk.NORMAL)
            messagebox.showerror(tr("Ошибка установки"), msg, parent=self.root)
            return

        self.btn_cancel.configure(text=tr("Готово"))
        self.btn_install.pack_forget()

        if self.var_launch.get() and exe_path and os.path.exists(exe_path):
            try:
                subprocess.Popen([exe_path], cwd=str(Path(exe_path).parent))
            except Exception:
                pass
            if not self._show_network():
                self._on_close()
        elif not self._show_network():
            messagebox.showinfo(tr("Установка завершена"), msg, parent=self.root)

    def _on_close(self) -> None:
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


def main() -> None:
    from src.common.tk_paths import fix_tk_paths
    fix_tk_paths()
    app = SetupWizardWin7App()
    app.run()


if __name__ == "__main__":
    main()
