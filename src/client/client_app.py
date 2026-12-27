# -*- coding: utf-8 -*-
"""
Графическое приложение клиентского агента QuaDesk Client (с иконкой в системном трее).
"""

import io
import os
import sys
import threading
import winreg
from pathlib import Path

from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QObject
from PyQt6.QtGui import QAction, QIcon, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSystemTrayIcon,
    QVBoxLayout,
    QWidget,
)

from src.common.lang import tr
from src.client.controller import LOGIN_TEXT, AgentController, change_password, login_state, service_installed
from src.common import auth
from src.common.config import APP_VERSION, DARK_STYLESHEET, DEFAULT_PORT, get_desktop_path
from src.common.icon_gen import create_brand_image

AUTORUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTORUN_NAME = "QuaDeskClientAgent"


def make_qicon(variant: str = "client") -> QIcon:
    img = create_brand_image(variant=variant, size=128)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    pix = QPixmap()
    pix.loadFromData(buf.getvalue(), "PNG")
    return QIcon(pix)


def is_autorun_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTORUN_KEY, 0, winreg.KEY_READ) as key:
            val, _ = winreg.QueryValueEx(key, AUTORUN_NAME)
            return bool(val)
    except Exception:
        return False


def set_autorun_enabled(enable: bool):
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTORUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
            if enable:
                exe_path = sys.executable
                if getattr(sys, "frozen", False):
                    cmd = f'"{exe_path}" --minimized'
                else:
                    script = str(Path(__file__).with_name("main.py"))
                    cmd = f'"{exe_path}" "{script}" --minimized'
                winreg.SetValueEx(key, AUTORUN_NAME, 0, winreg.REG_SZ, cmd)
            else:
                try:
                    winreg.DeleteValue(key, AUTORUN_NAME)
                except FileNotFoundError:
                    pass
    except Exception:
        pass


class AgentSignals(QObject):
    login_signal = pyqtSignal(str)
    log_signal = pyqtSignal(str)
    status_signal = pyqtSignal(int)


class QuaDeskClientWindow(QMainWindow):
    def __init__(self, start_minimized: bool = False):
        super().__init__()
        self.setWindowTitle(f"QuaDesk Client Agent v{APP_VERSION}")
        self.setMinimumSize(560, 520)
        self.resize(600, 580)

        self.app_icon = make_qicon("client")
        self.setWindowIcon(self.app_icon)

        self.signals = AgentSignals()
        self.signals.log_signal.connect(self._append_log)
        self.signals.status_signal.connect(self._update_session_count)

        self.controller = AgentController(self.signals.log_signal.emit, self.signals.status_signal.emit)

        self._build_ui()
        self.signals.login_signal.connect(self._show_login)
        self._setup_tray()

        self.controller.start()

        # Периодическое обновление Tailscale IP на случай переподключения VPN
        self.ip_timer = QTimer(self)
        self.ip_timer.timeout.connect(self._refresh_network_info)
        self.ip_timer.start(8000)
        QTimer.singleShot(1500, self._refresh_network_info)

        if start_minimized:
            QTimer.singleShot(100, self.hide)
        else:
            self.show()

    @property
    def server(self):
        return self.controller.server

    def _build_ui(self):
        root = QWidget()
        root.setObjectName("RootWidget")
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(14)

        # Верхняя карточка статуса
        header_card = QFrame()
        header_card.setStyleSheet(
            "QFrame { background-color: #161B22; border: 1px solid #30363D; border-radius: 10px; }"
        )
        h_layout = QHBoxLayout(header_card)
        h_layout.setContentsMargins(16, 14, 16, 14)

        title_col = QVBoxLayout()
        title_lbl = QLabel(tr("QuaDesk — Клиентский агент"))
        title_lbl.setStyleSheet("font-size: 17px; font-weight: 700; color: #FFFFFF; border: none;")
        self.subtitle_lbl = QLabel(
            tr("Компьютер: {0}   •   Tailscale IP: {1}").format(self.server.hostname, self.server.tailscale_ip)
        )
        self.subtitle_lbl.setStyleSheet("font-size: 13px; color: #58A6FF; font-weight: 600; border: none;")
        title_col.addWidget(title_lbl)
        title_col.addWidget(self.subtitle_lbl)

        self.badge_lbl = QLabel(tr("● Ожидание подключений"))
        self.badge_lbl.setStyleSheet(
            "background-color: #122D1F; color: #3FB950; border: 1px solid #2EA043; "
            "border-radius: 14px; padding: 6px 14px; font-weight: 700; font-size: 12px;"
        )

        h_layout.addLayout(title_col, 1)
        h_layout.addWidget(self.badge_lbl, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(header_card)

        # Настройки доступа и папок
        settings_card = QFrame()
        settings_card.setStyleSheet(
            "QFrame { background-color: #161B22; border: 1px solid #30363D; border-radius: 10px; }"
        )
        s_layout = QVBoxLayout(settings_card)
        s_layout.setContentsMargins(16, 14, 16, 14)
        s_layout.setSpacing(10)

        self.chk_control = QCheckBox(tr("Разрешить удаленное управление мышью и клавиатурой"))
        self.chk_control.setChecked(self.server.allow_control)
        self.chk_control.toggled.connect(self._on_toggle_control)

        self.chk_clipboard = QCheckBox(tr("Автоматически помещать принятые файлы в буфер обмена (Ctrl+V)"))
        self.chk_clipboard.setChecked(self.server.auto_clipboard_on_receive)
        self.chk_clipboard.toggled.connect(self._on_toggle_clipboard)

        self.chk_autorun = QCheckBox(tr("Запускать агент автоматически при входе в Windows (в системном трее)"))
        self.chk_autorun.setChecked(is_autorun_enabled())
        self.chk_autorun.toggled.connect(set_autorun_enabled)

        s_layout.addWidget(self.chk_control)
        s_layout.addWidget(self.chk_clipboard)
        s_layout.addWidget(self.chk_autorun)
        for name, text in (("web_enabled", tr("Пульт с телефона через браузер (только в сети Tailscale)")),
                           ("admin_from_lan", tr("Разрешить команды и обновления из локальной сети"))):
            box = QCheckBox(text)
            box.setChecked(bool(self.server.setting(name)))
            box.toggled.connect(lambda on, n=name: self.server.set_setting(n, on))
            s_layout.addWidget(box)

        login_row = QHBoxLayout()
        self.login_lbl = QLabel()
        self.login_lbl.setStyleSheet("border: none; font-weight: 600;")
        btn_password = QPushButton(tr("Пароль…"))
        btn_password.clicked.connect(self._change_password)
        login_row.addWidget(self.login_lbl, 1)
        login_row.addWidget(btn_password)
        s_layout.addLayout(login_row)

        # Папка приема файлов по умолчанию
        folder_row = QHBoxLayout()
        folder_lbl = QLabel(tr("Папка приема по умолчанию:"))
        folder_lbl.setStyleSheet("color: #8B949E; border: none;")
        self.folder_edit = QLineEdit(self.server.incoming_dir)
        self.folder_edit.setReadOnly(True)
        btn_browse = QPushButton(tr("Изменить..."))
        btn_browse.clicked.connect(self._choose_folder)
        btn_open_folder = QPushButton(tr("Открыть"))
        btn_open_folder.clicked.connect(lambda: os.startfile(self.server.incoming_dir))

        folder_row.addWidget(folder_lbl)
        folder_row.addWidget(self.folder_edit, 1)
        folder_row.addWidget(btn_browse)
        folder_row.addWidget(btn_open_folder)
        s_layout.addLayout(folder_row)

        layout.addWidget(settings_card)

        # Журнал событий
        log_lbl = QLabel(tr("Журнал подключений и передачи файлов:"))
        log_lbl.setStyleSheet("color: #8B949E; font-weight: 600;")
        layout.addWidget(log_lbl)

        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(2000)
        self.log_view.setStyleSheet(
            "QPlainTextEdit { background-color: #090D11; color: #C9D1D9; font-family: 'Consolas', monospace; font-size: 12px; border: 1px solid #21262D; border-radius: 8px; padding: 8px; }"
        )
        layout.addWidget(self.log_view, 1)

        # Нижняя панель кнопок
        bottom_row = QHBoxLayout()
        btn_copy_ip = QPushButton(tr("Скопировать Tailscale IP"))
        btn_copy_ip.clicked.connect(self._copy_ip)
        btn_hide_tray = QPushButton(tr("Свернуть в трей"))
        btn_hide_tray.clicked.connect(self.hide)
        btn_quit = QPushButton(tr("Остановить и выйти"))
        btn_quit.setObjectName("DangerButton")
        btn_quit.clicked.connect(self._quit_app)

        bottom_row.addWidget(btn_copy_ip)
        bottom_row.addStretch(1)
        bottom_row.addWidget(btn_hide_tray)
        bottom_row.addWidget(btn_quit)
        layout.addLayout(bottom_row)

    def _setup_tray(self):
        self.tray = QSystemTrayIcon(self.app_icon, self)
        self.tray.setToolTip(f"QuaDesk Client ({self.server.hostname} — {self.server.tailscale_ip})")

        menu = QMenu()
        act_show = QAction(tr("Открыть окно агента"), self)
        act_show.triggered.connect(self._restore_from_tray)
        act_desktop = QAction(tr("Открыть папку входящих файлов"), self)
        act_desktop.triggered.connect(lambda: os.startfile(self.server.incoming_dir))
        act_quit = QAction(tr("Полный выход"), self)
        act_quit.triggered.connect(self._quit_app)

        menu.addAction(act_show)
        menu.addAction(act_desktop)
        menu.addSeparator()
        menu.addAction(act_quit)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self._restore_from_tray()

    def _restore_from_tray(self):
        self.showNormal()
        self.activateWindow()
        self.raise_()

    def _on_toggle_control(self, checked: bool):
        self.server.allow_control = checked
        state = tr("разрешено") if checked else tr("заблокировано (только просмотр)")
        self.server.log(tr("Удаленное управление мышью и клавиатурой: {0}").format(state))

    def _on_toggle_clipboard(self, checked: bool):
        self.server.auto_clipboard_on_receive = checked

    def _choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, tr("Выберите папку для входящих файлов"), self.server.incoming_dir)
        if folder:
            self.server.incoming_dir = folder
            self.folder_edit.setText(folder)
            self.server.log(tr("Папка приема по умолчанию изменена на: {0}").format(folder))

    def _copy_ip(self):
        QApplication.clipboard().setText(self.server.tailscale_ip)
        self.server.log(tr("IP-адрес {0} скопирован в буфер обмена").format(self.server.tailscale_ip))

    def _refresh_network_info(self):
        server = self.server
        mode = tr("служба") if server.role == "user" else tr("без службы")

        def work():
            from src.common.tailscale import get_local_tailscale_info
            server.hostname, server.tailscale_ip = get_local_tailscale_info()
            self.signals.login_signal.emit(login_state())

        threading.Thread(target=work, daemon=True).start()
        self.subtitle_lbl.setText(f"{server.hostname}   •   {server.tailscale_ip}   •   {mode}")

    def _show_login(self, state: str):
        self.login_lbl.setText(LOGIN_TEXT[state])
        self.login_lbl.setStyleSheet("border: none; font-weight: 600; color: %s;" % (
            "#3FB950" if state == "password" else "#D29922"))

    def _change_password(self):
        def work():
            change_password()
            self.signals.login_signal.emit(login_state())

        threading.Thread(target=work, daemon=True).start()

    def _append_log(self, line: str):
        self.log_view.appendPlainText(line)

    def _update_session_count(self, count: int):
        if count > 0:
            self.badge_lbl.setText(tr("● Активно подключений: {0}").format(count))
            self.badge_lbl.setStyleSheet(
                "background-color: #0D2D48; color: #58A6FF; border: 1px solid #1F6FEB; "
                "border-radius: 14px; padding: 6px 14px; font-weight: 700; font-size: 12px;"
            )
        else:
            self.badge_lbl.setText(tr("● Ожидание подключений"))
            self.badge_lbl.setStyleSheet(
                "background-color: #122D1F; color: #3FB950; border: 1px solid #2EA043; "
                "border-radius: 14px; padding: 6px 14px; font-weight: 700; font-size: 12px;"
            )

    def closeEvent(self, event):
        # При нажатии на крестик сворачиваем в системный трей, чтобы агент не обрывал связь
        if self.tray.isVisible():
            event.ignore()
            self.hide()
            self.tray.showMessage(
                tr("QuaDesk Client продолжает работу"),
                tr("Агент свернут в системный трей и готов к подключению по Tailscale."),
                QSystemTrayIcon.MessageIcon.Information,
                2000,
            )
        else:
            self._quit_app()

    def _quit_app(self):
        if not self.controller.quit():
            QMessageBox.information(self, "QuaDesk", tr("Служба QuaDesk продолжает работать: чтобы остановить её, нужны права администратора."))
        self.tray.hide()
        QApplication.quit()


class PasswordWindow(QDialog):
    """Отдельное окно с правами администратора, см. controller.change_password."""

    def __init__(self):
        super().__init__()
        self.setWindowTitle(tr("QuaDesk: пароль"))
        self.setWindowIcon(make_qicon("client"))
        self.setFixedWidth(470)
        layout = QVBoxLayout(self)
        text = QLabel(tr("Этот пароль спросит QuaDesk при подключении к этому компьютеру."))
        text.setWordWrap(True)
        self.edit, self.again = QLineEdit(), QLineEdit()
        for edit, hint in ((self.edit, tr("Новый пароль, не короче %d символов") % auth.MIN_LENGTH), (self.again, tr("Ещё раз"))):
            edit.setEchoMode(QLineEdit.EchoMode.Password)
            edit.setPlaceholderText(hint)
        self.no_password = QCheckBox(tr("Без пароля: пускать всех, кто видит этот ПК в сети"))
        self.no_password.toggled.connect(lambda on: (self.edit.setEnabled(not on), self.again.setEnabled(not on)))
        self.note = QLabel()
        self.note.setStyleSheet("color: #F85149;")
        button = QPushButton(tr("Сохранить"))
        button.setObjectName("PrimaryButton")
        button.clicked.connect(self._save)
        for w in (text, self.edit, self.again, self.no_password, self.note, button):
            layout.addWidget(w)

    def _save(self):
        password = "" if self.no_password.isChecked() else self.edit.text()
        if not self.no_password.isChecked():
            if len(password) < auth.MIN_LENGTH:
                self.note.setText(tr("Пароль слишком короткий"))
                return
            if password != self.again.text():
                self.note.setText(tr("Пароли не совпадают"))
                return
        try:
            auth.save_password(password, for_user=not service_installed())
        except OSError as e:
            self.note.setText(tr("Не удалось сохранить: %s") % e)
            return
        self.accept()


def password_main():
    app = QApplication(sys.argv)
    app.setStyleSheet(DARK_STYLESHEET)
    sys.exit(0 if PasswordWindow().exec() else 1)


def main():
    from src.common.single_instance import acquire_single_instance

    start_min = "--minimized" in sys.argv
    mutex = acquire_single_instance(
        "Local\\QuaDeskClientAgent_SingleInstance",
        window_title_substring="" if start_min else "QuaDesk Client Agent",
    )
    if mutex is None:
        sys.exit(0)

    app = QApplication(sys.argv)
    app.setStyleSheet(DARK_STYLESHEET)
    app.setQuitOnLastWindowClosed(False)
    _win = QuaDeskClientWindow(start_minimized=start_min)
    _win._single_instance_mutex = mutex
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
