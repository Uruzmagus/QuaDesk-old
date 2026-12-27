# -*- coding: utf-8 -*-
"""
Графический мастер установки (Setup Wizard) для QuaDesk Client и QuaDesk Control Center.
Распаковывает встроенный payload.zip в выбранную папку установки,
создает ярлыки на Рабочем столе и в меню «Пуск», настраивает автозапуск и деинсталлятор.
"""

import io
import json
import os
import subprocess
import sys
import threading
import time
import winreg
import zipfile
from pathlib import Path

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from src.common.lang import tr
from src.common.config import APP_VERSION, DARK_STYLESHEET, SERVICE_NAME, get_desktop_path
from src.common import auth
from src.common.icon_gen import create_brand_image
from src.common.tailscale_setup import installed_exe, read_state, steps
from src.installer.legacy import password_from_args, remove_old_agent
from src.installer.network_page import NetworkDialog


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
    # По умолчанию — Центр Управления
    return {
        "mode": "control",
        "title": "QuaDesk Control Center",
        "exe_name": "QuaDeskControl.exe",
        "folder_name": "QuaDesk Control",
        "shortcut_name": "QuaDesk Control Center",
        "default_autorun": False,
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


def create_windows_shortcut(target_exe: Path, shortcut_path: Path, description: str, icon_path: Path):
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


class InstallSignals(QObject):
    progress = pyqtSignal(int, str)
    finished = pyqtSignal(bool, str, str)
    network = pyqtSignal(dict)


class SetupWizardWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.meta = load_installer_meta()
        self.mode = self.meta.get("mode", "control")
        self.app_title = self.meta.get("title", "QuaDesk")
        self.exe_name = self.meta.get("exe_name", "QuaDeskControl.exe")
        self.folder_name = self.meta.get("folder_name", "QuaDesk")
        self.shortcut_name = self.meta.get("shortcut_name", self.app_title)

        self.setWindowTitle(tr("Установка — {0} v{1}").format(self.app_title, APP_VERSION))
        self.setFixedSize(620, 490 + (0 if installed_exe() else 40) + (130 if self.mode == "client" else 0))

        img = create_brand_image(variant="installer", size=128)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        pix = QPixmap()
        pix.loadFromData(buf.getvalue(), "PNG")
        self.setWindowIcon(QIcon(pix))

        self.signals = InstallSignals()
        self.signals.progress.connect(self._on_progress)
        self.signals.finished.connect(self._on_finished)
        self.signals.network.connect(self._on_network)
        self.network_state: dict = {}

        self.installed_exe_path: str = ""
        self._build_ui()

        if "--silent" in sys.argv:
            self._start_install()

    def _build_ui(self):
        root = QWidget()
        root.setObjectName("RootWidget")
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(14)

        # Баннер приветствия
        banner = QFrame()
        banner.setStyleSheet(
            "QFrame { background-color: #161B22; border: 1px solid #30363D; border-radius: 12px; }"
        )
        b_layout = QHBoxLayout(banner)
        b_layout.setContentsMargins(18, 16, 18, 16)
        b_layout.setSpacing(16)

        icon_lbl = QLabel()
        brand_img = create_brand_image(variant=self.mode, size=64)
        buf = io.BytesIO()
        brand_img.save(buf, format="PNG")
        pix = QPixmap()
        pix.loadFromData(buf.getvalue(), "PNG")
        icon_lbl.setPixmap(pix)
        icon_lbl.setStyleSheet("border: none;")

        text_col = QVBoxLayout()
        title_lbl = QLabel(tr("Мастер установки {0}").format(self.app_title))
        title_lbl.setStyleSheet("font-size: 18px; font-weight: 800; color: #FFFFFF; border: none;")
        sub_lbl = QLabel(tr("{0}\nВерсия: {1} (Windows x64)").format(tr("Агент для компьютеров, которыми управляют")
                                                                  if self.meta["mode"] == "client" else
                                                                  tr("Центр одновременного управления компьютерами в сети Tailscale"), APP_VERSION))
        sub_lbl.setStyleSheet("font-size: 12px; color: #8B949E; border: none;")
        sub_lbl.setWordWrap(True)
        text_col.addWidget(title_lbl)
        text_col.addWidget(sub_lbl)

        b_layout.addWidget(icon_lbl)
        b_layout.addLayout(text_col, 1)
        layout.addWidget(banner)

        # Выбор папки установки
        dir_card = QFrame()
        dir_card.setStyleSheet(
            "QFrame { background-color: #161B22; border: 1px solid #30363D; border-radius: 10px; }"
        )
        d_layout = QVBoxLayout(dir_card)
        d_layout.setContentsMargins(16, 14, 16, 14)
        d_layout.setSpacing(10)

        dir_lbl = QLabel(tr("Папка установки:"))
        dir_lbl.setStyleSheet("font-weight: 600; color: #E6EDF3; border: none;")
        d_layout.addWidget(dir_lbl)

        default_base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        default_dir = str(Path(default_base) / "Programs" / self.folder_name)
        if self.mode == "client":
            # Службе нельзя работать из папки, куда может писать любая программа
            default_dir = str(Path(os.environ.get("ProgramW6432") or os.environ["ProgramFiles"]) / self.folder_name)

        for arg in sys.argv[1:]:
            if arg.startswith("--dir="):
                default_dir = arg[6:]

        dir_row = QHBoxLayout()
        self.dir_edit = QLineEdit(default_dir)
        btn_browse = QPushButton(tr("Обзор..."))
        btn_browse.clicked.connect(self._browse_dir)
        dir_row.addWidget(self.dir_edit, 1)
        dir_row.addWidget(btn_browse)
        d_layout.addLayout(dir_row)

        # Опции установки
        self.chk_desktop = QCheckBox(tr("Создать ярлык на Рабочем столе"))
        self.chk_desktop.setChecked(True)

        self.chk_startmenu = QCheckBox(tr("Создать ярлык в меню «Пуск»"))
        self.chk_startmenu.setChecked(True)

        self.chk_autorun = QCheckBox(tr("Работать как служба: доступ сразу после включения ПК, экран входа и UAC"))
        self.chk_autorun.setChecked(bool(self.meta.get("default_autorun", False)))
        if self.mode != "client":
            self.chk_autorun.setText(tr("Запускать Центр Управления автоматически при входе в Windows"))

        self.chk_launch_now = QCheckBox(tr("Запустить {0} сразу после установки").format(self.app_title))
        self.chk_launch_now.setChecked(True)

        d_layout.addWidget(self.chk_desktop)
        d_layout.addWidget(self.chk_startmenu)
        d_layout.addWidget(self.chk_autorun)
        d_layout.addWidget(self.chk_launch_now)

        self.chk_tailscale = QCheckBox(tr("Установить Tailscale: без него ПК не увидят друг друга (на этом ПК не найден)"))
        self.chk_tailscale.setChecked(True)
        self.chk_tailscale.setVisible(not installed_exe())
        d_layout.addWidget(self.chk_tailscale)
        layout.addWidget(dir_card)

        if self.mode == "client":
            self._build_password(layout)

        # Прогресс установки
        self.status_lbl = QLabel(tr("Нажмите «Установить», чтобы начать установку."))
        self.status_lbl.setStyleSheet("color: #8B949E; font-size: 12px;")
        layout.addWidget(self.status_lbl)

        self.progress_bar = QProgressBar()
        self.progress_bar.setValue(0)
        self.progress_bar.setFixedHeight(22)
        layout.addWidget(self.progress_bar)

        layout.addStretch(1)

        # Нижние кнопки
        btn_row = QHBoxLayout()
        self.btn_cancel = QPushButton(tr("Отмена"))
        self.btn_cancel.clicked.connect(self.close)

        self.btn_install = QPushButton(tr("🚀 Установить"))
        self.btn_install.setObjectName("PrimaryButton")
        self.btn_install.setMinimumWidth(160)
        self.btn_install.setMinimumHeight(36)
        self.btn_install.clicked.connect(self._start_install)

        btn_row.addStretch(1)
        btn_row.addWidget(self.btn_cancel)
        btn_row.addWidget(self.btn_install)
        layout.addLayout(btn_row)

    def _build_password(self, layout):
        self.has_password = auth.is_configured()
        card = QFrame()
        card.setStyleSheet("QFrame { background-color: #161B22; border: 1px solid #30363D; border-radius: 10px; }")
        col = QVBoxLayout(card)
        col.setContentsMargins(16, 12, 16, 12)
        title = QLabel(tr("Пароль для подключения к этому ПК:"))
        title.setStyleSheet("font-weight: 600; border: none;")
        col.addWidget(title)
        row = QHBoxLayout()
        self.pass_edit, self.pass_again = QLineEdit(), QLineEdit()
        first = tr("Оставьте пустым, чтобы не менять") if self.has_password else tr("Не короче %d символов") % auth.MIN_LENGTH
        for edit, hint in ((self.pass_edit, first), (self.pass_again, tr("Ещё раз"))):
            edit.setEchoMode(QLineEdit.EchoMode.Password)
            edit.setPlaceholderText(hint)
            row.addWidget(edit)
        col.addLayout(row)
        self.chk_open = QCheckBox(tr("Без пароля: пускать всех, кто видит этот ПК в сети"))
        self.chk_open.toggled.connect(lambda on: (self.pass_edit.setEnabled(not on), self.pass_again.setEnabled(not on)))
        col.addWidget(self.chk_open)
        layout.addWidget(card)

    def _chosen_password(self):
        """(пароль, ошибка). Пароль None - оставить прежний, "" - вход без пароля."""
        if self.mode != "client":
            return None, ""
        if "--silent" in sys.argv:
            password = password_from_args(sys.argv[1:])
            if password is None and not self.has_password:
                return None, tr("Для тихой установки нужен параметр --password=... или --no-password")
            if password and len(password) < auth.MIN_LENGTH:
                return None, tr("Пароль слишком короткий")
            return password, ""
        if self.chk_open.isChecked():
            return "", ""
        password = self.pass_edit.text()
        if not password and self.has_password:
            return None, ""
        if len(password) < auth.MIN_LENGTH:
            return None, tr("Придумайте пароль не короче %d символов") % auth.MIN_LENGTH
        return password, "" if password == self.pass_again.text() else tr("Пароли не совпадают")

    def _browse_dir(self):
        chosen = QFileDialog.getExistingDirectory(self, tr("Выберите папку для установки"), self.dir_edit.text())
        if chosen:
            self.dir_edit.setText(str(Path(chosen) / self.folder_name))

    def _start_install(self):
        self.password, problem = self._chosen_password()
        if problem:
            if "--silent" in sys.argv:
                os._exit(2)
            self.status_lbl.setText(problem)
            self.status_lbl.setStyleSheet("color: #F85149; font-size: 12px;")
            return
        self.status_lbl.setStyleSheet("color: #8B949E; font-size: 12px;")
        target_dir = Path(self.dir_edit.text().strip())
        self.btn_install.setEnabled(False)
        self.dir_edit.setEnabled(False)

        make_desktop = self.chk_desktop.isChecked()
        make_start = self.chk_startmenu.isChecked()
        make_autorun = self.chk_autorun.isChecked()

        threading.Thread(
            target=self._install_worker,
            args=(target_dir, make_desktop, make_start, make_autorun),
            daemon=True,
        ).start()

    def _install_worker(self, target_dir: Path, make_desktop: bool, make_start: bool, make_autorun: bool):
        try:
            self.signals.progress.emit(10, tr("Создание директории установки..."))
            target_dir.mkdir(parents=True, exist_ok=True)

            # Остановим старый процесс, если он уже запущен при обновлении
            try:
                if self.mode == "client":
                    remove_old_agent()
                    subprocess.run(["sc", "stop", SERVICE_NAME], capture_output=True, creationflags=0x08000000)
                subprocess.run(
                    ["taskkill", "/F", "/IM", self.exe_name],
                    capture_output=True,
                    creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
                )
            except Exception:
                pass

            payload_zip = get_resource_path("payload.zip")
            if not payload_zip.exists():
                self.signals.finished.emit(False, tr("Архив программы payload.zip не найден внутри установщика."), "")
                return

            self.signals.progress.emit(35, tr("Распаковка файлов {0}...").format(self.app_title))
            unpack(payload_zip, target_dir)

            target_exe = target_dir / self.exe_name
            icon_file = target_dir / f"quadesk_{self.mode}.ico"

            self.signals.progress.emit(65, tr("Создание ярлыков Windows..."))
            if make_desktop:
                desktop_lnk = get_desktop_path() / f"{self.shortcut_name}.lnk"
                create_windows_shortcut(target_exe, desktop_lnk, self.app_title, icon_file)

            if make_start:
                appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
                start_dir = Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "QuaDesk"
                start_dir.mkdir(parents=True, exist_ok=True)
                start_lnk = start_dir / f"{self.shortcut_name}.lnk"
                create_windows_shortcut(target_exe, start_lnk, self.app_title, icon_file)

            self.signals.progress.emit(80, tr("Настройка параметров автозапуска и деинсталлятора..."))
            # Автозапуск
            # Для клиента создаём задачу Планировщика с правами администратора (RL HIGHEST),
            # чтобы удалённое управление НЕ зависало в Диспетчере задач и окнах администратора!
            run_key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
            reg_val_name = f"QuaDesk_{self.mode.capitalize()}"
            c_flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            elevated_task_ok = False
            if self.mode == "client":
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
                            creationflags=c_flags,
                        )
                        elevated_task_ok = (res_task.returncode == 0)
                    else:
                        subprocess.run(
                            ["schtasks", "/Delete", "/TN", "QuaDeskClientAgent", "/F"],
                            capture_output=True,
                            creationflags=c_flags,
                        )
                except Exception:
                    pass

            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key_path, 0, winreg.KEY_SET_VALUE) as key:
                    if make_autorun and not elevated_task_ok:
                        arg = " --minimized" if self.mode == "client" else ""
                        winreg.SetValueEx(key, reg_val_name, 0, winreg.REG_SZ, f'"{target_exe}"{arg}')
                    else:
                        try:
                            winreg.DeleteValue(key, reg_val_name)
                        except FileNotFoundError:
                            pass
            except Exception:
                pass

            # Агент 1.x сам прописывал второй автозапуск: без замены после перезагрузки запустилась бы старая версия
            if self.mode == "client":
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key_path, 0, winreg.KEY_SET_VALUE) as key:
                    if make_autorun:
                        winreg.SetValueEx(key, "QuaDeskClientAgent", 0, winreg.REG_SZ, f'"{target_exe}" --minimized')
                    else:
                        try:
                            winreg.DeleteValue(key, "QuaDeskClientAgent")
                        except FileNotFoundError:
                            pass

            # Создание скрипта деинсталляции Uninstall.cmd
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
                lines.append('reg delete "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run" /v QuaDeskClientAgent /f >nul 2>&1')
            lines += [
                f'reg delete "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run" /v "{reg_val_name}" /f >nul 2>&1',
                "powershell -NoProfile -Command \"Remove-Item -ErrorAction SilentlyContinue -LiteralPath "
                f"(Join-Path ([Environment]::GetFolderPath('Desktop')) '{self.shortcut_name}.lnk')\"",
                f"echo {self.app_title}: removed. You can delete this folder now.",
                "pause",
            ]
            uninst_cmd.write_bytes("\r\n".join(lines + [""]).encode("ascii"))

            # Автоматическое открытие порта в Брандмауэре Windows (для всех профилей сети)
            if self.mode == "client":
                self.signals.progress.emit(90, tr("Настройка службы и брандмауэра..."))
                if self.password is not None:
                    auth.save_password(self.password, for_user=not make_autorun)
                res = subprocess.run([str(target_exe), "--install-service" if make_autorun else "--disable-service"], timeout=60,
                                     creationflags=0x08000000)
                if res.returncode != 0:
                    raise RuntimeError(tr("Не удалось установить службу QuaDesk (код %d)") % res.returncode)

            self.signals.progress.emit(95, tr("Проверка Tailscale..."))
            self.signals.network.emit(read_state())
            self.signals.progress.emit(100, tr("Установка успешно завершена!"))
            self.signals.finished.emit(True, tr("{0} успешно установлен в:\n{1}").format(self.app_title, target_dir), str(target_exe))
        except Exception as e:
            self.signals.finished.emit(False, tr("Ошибка при установке: {0}").format(e), "")

    def _on_progress(self, val: int, text: str):
        self.progress_bar.setValue(val)
        self.status_lbl.setText(text)

    def _on_network(self, state: dict):
        self.network_state = state

    def _show_network(self) -> bool:
        """Окно с шагами настройки Tailscale; False - на этом ПК всё уже настроено."""
        state = self.network_state
        if not state or all(s["done"] for s in steps(state, self.mode)):
            return False
        self.hide()
        NetworkDialog(self.mode, state, auto_install=self.chk_tailscale.isChecked()).exec()
        return True

    def _on_finished(self, ok: bool, msg: str, exe_path: str):
        if "--silent" in sys.argv:
            if ok and exe_path:
                subprocess.Popen([exe_path, "--minimized"], cwd=str(Path(exe_path).parent))
            os._exit(0 if ok else 1)
        if not ok:
            self.btn_install.setEnabled(True)
            self.dir_edit.setEnabled(True)
            QMessageBox.critical(self, tr("Ошибка установки"), msg)
            return

        self.installed_exe_path = exe_path
        self.btn_cancel.setText(tr("Готово"))
        self.btn_install.setVisible(False)

        if self.chk_launch_now.isChecked() and exe_path and os.path.exists(exe_path):
            try:
                subprocess.Popen([exe_path], cwd=str(Path(exe_path).parent))
            except Exception:
                pass
            self._show_network()
            self.close()
        elif self._show_network():
            self.close()
        else:
            QMessageBox.information(self, tr("Установка завершена"), msg)


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(DARK_STYLESHEET)
    win = SetupWizardWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
