# -*- coding: utf-8 -*-
"""
Конфигурация, константы и единая дизайн-система QuaDesk.
"""

from __future__ import annotations

from src.common.lang import tr
import json
import os
import sys
from pathlib import Path

APP_NAME = "QuaDesk"
APP_VERSION = "1.0.0"
DEFAULT_PORT = int(os.environ.get("QUADESK_PORT", "49880"))
SERVICE_NAME = "QuaDeskAgent"
AGENT_TASK = os.environ.get("QUADESK_TASK", "QuaDeskClientAgent")
SAS_EVENT = "Global\\QuaDeskSendSAS"
# Порт веб-пульта для телефона (слушает только на Tailscale-адресе)
WEB_PORT = DEFAULT_PORT + 2
DISCOVERY_TIMEOUT = 1.5

def user_agent_port() -> int:
    """Порт (только 127.0.0.1) агента вошедшего пользователя, когда наружу отвечает служба."""
    import ctypes
    sid = ctypes.c_ulong(0)
    ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(sid))
    return DEFAULT_PORT + 100 + sid.value % 400


# Размер чанка при передаче файлов (256 КБ для максимальной скорости по Tailscale)
FILE_CHUNK_SIZE = 256 * 1024

# Папка по умолчанию для принятых файлов (Рабочий стол пользователя)
def get_desktop_path() -> Path:
    try:
        import ctypes.wintypes
        CSIDL_DESKTOPDIRECTORY = 0x0010
        buf = ctypes.create_unicode_buffer(ctypes.wintypes.MAX_PATH)
        ctypes.windll.shell32.SHGetFolderPathW(None, CSIDL_DESKTOPDIRECTORY, None, 0, buf)
        if buf.value and os.path.isdir(buf.value):
            return Path(buf.value)
    except Exception:
        pass
    desktop = Path.home() / "Desktop"
    if desktop.exists():
        return desktop
    desktop_ru = Path.home() / "Рабочий стол"
    if desktop_ru.exists():
        return desktop_ru
    return Path.home()


def get_special_folders() -> dict[str, str]:
    """Возвращает словарь быстрых папок пользователя (Рабочий стол, Загрузки, Документы, Диски)."""
    folders = {}
    desktop = get_desktop_path()
    folders[tr("Рабочий стол")] = str(desktop)

    downloads = Path.home() / "Downloads"
    if not downloads.exists():
        downloads = Path.home() / "Загрузки"
    if downloads.exists():
        folders[tr("Загрузки")] = str(downloads)

    docs = Path.home() / "Documents"
    if not docs.exists():
        docs = Path.home() / "Документы"
    if docs.exists():
        folders[tr("Документы")] = str(docs)

    folders[tr("Домашняя")] = str(Path.home())

    # Доступные локальные диски
    for letter in "CDEFGHIJ":
        drive = f"{letter}:\\"
        if os.path.exists(drive):
            folders[tr("Диск {0}:").format(letter)] = drive

    return folders


def get_app_data_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_shared_settings_file() -> Path:
    """Настройки агента, общие для службы и окна в трее."""
    base = os.environ.get("QUADESK_DATA") or os.environ.get("PROGRAMDATA") or r"C:\ProgramData"
    path = Path(base) / APP_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path / "agent_settings.json"


AGENT_DEFAULTS = {
    "allow_control": True,
    "auto_clipboard_on_receive": True,
    "incoming_dir": "",
    "web_enabled": True,
    # Команды и обновления с адресов вне Tailscale (например, через мост)
    "admin_from_lan": False,
}


def load_agent_settings() -> dict:
    data = dict(AGENT_DEFAULTS)
    try:
        loaded = json.loads(get_shared_settings_file().read_text(encoding="utf-8"))
        if isinstance(loaded, dict):
            data.update({k: v for k, v in loaded.items() if k in AGENT_DEFAULTS})
    except (OSError, ValueError):
        pass
    return data


def save_agent_settings(**changes) -> bool:
    data = load_agent_settings()
    data.update(changes)
    path = get_shared_settings_file()
    tmp = path.with_suffix(".%d.tmp" % os.getpid())
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(str(tmp), str(path))
        return True
    except OSError:
        return False


# Современная темная тема (Slate / Indigo Pro) для PyQt6
DARK_STYLESHEET = """
QMainWindow, QDialog, QWidget#RootWidget {
    background-color: #0D1117;
    color: #E6EDF3;
    font-family: 'Segoe UI', -apple-system, sans-serif;
    font-size: 13px;
}

QLabel {
    color: #E6EDF3;
    font-family: 'Segoe UI', sans-serif;
}

QPushButton {
    background-color: #21262D;
    color: #E6EDF3;
    border: 1px solid #30363D;
    border-radius: 6px;
    padding: 6px 12px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #30363D;
    border-color: #8B949E;
}

QPushButton:pressed {
    background-color: #161B22;
}

QPushButton:disabled {
    background-color: #161B22;
    color: #484F58;
    border-color: #21262D;
}

QPushButton#PrimaryButton {
    background-color: #238636;
    color: #FFFFFF;
    border: 1px solid #2EA043;
}

QPushButton#PrimaryButton:hover {
    background-color: #2EA043;
}

QPushButton#AccentButton {
    background-color: #1F6FEB;
    color: #FFFFFF;
    border: 1px solid #388BFD;
}

QPushButton#AccentButton:hover {
    background-color: #388BFD;
}

QPushButton#DangerButton {
    background-color: #DA3633;
    color: #FFFFFF;
    border: 1px solid #F85149;
}

QPushButton#DangerButton:hover {
    background-color: #F85149;
}

QLineEdit, QComboBox, QSpinBox {
    background-color: #0D1117;
    color: #E6EDF3;
    border: 1px solid #30363D;
    border-radius: 6px;
    padding: 5px 10px;
    selection-background-color: #1F6FEB;
}

QLineEdit:focus, QComboBox:focus, QSpinBox:focus {
    border-color: #388BFD;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #161B22;
    color: #E6EDF3;
    border: 1px solid #30363D;
    selection-background-color: #1F6FEB;
}

QToolTip {
    background-color: #1C2128;
    color: #E6EDF3;
    border: 1px solid #58A6FF;
    border-radius: 6px;
    padding: 6px 10px;
    font-size: 12px;
}

QTreeWidget, QListWidget, QTableWidget, QTextEdit, QPlainTextEdit {
    background-color: #0D1117;
    color: #E6EDF3;
    border: 1px solid #21262D;
    border-radius: 6px;
     alternate-background-color: #131820;
}

QTabWidget::pane {
    border: 1px solid #30363D;
    border-radius: 6px;
}

QTabBar::tab {
    background: #161B22;
    color: #8B949E;
    border: 1px solid #30363D;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    padding: 5px 12px;
    margin-right: 2px;
}

QTabBar::tab:selected {
    background: #21262D;
    color: #E6EDF3;
}

QHeaderView::section {
    background-color: #161B22;
    color: #8B949E;
    border: none;
    border-bottom: 1px solid #21262D;
    border-right: 1px solid #21262D;
    padding: 5px 8px;
    font-weight: 600;
}

QScrollBar:vertical {
    background: #0D1117;
    width: 8px;
    margin: 0px;
}

QScrollBar::handle:vertical {
    background: #30363D;
    min-height: 24px;
    border-radius: 4px;
}

QScrollBar::handle:vertical:hover {
    background: #484F58;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar:horizontal {
    background: #0D1117;
    height: 8px;
    margin: 0px;
}

QScrollBar::handle:horizontal {
    background: #30363D;
    min-width: 24px;
    border-radius: 4px;
}

QProgressBar {
    background-color: #161B22;
    border: 1px solid #30363D;
    border-radius: 6px;
    text-align: center;
    color: #FFFFFF;
    font-weight: 600;
}

QProgressBar::chunk {
    background-color: #1F6FEB;
    border-radius: 5px;
}

QSplitter::handle {
    background-color: #21262D;
}

QSplitter::handle:hover {
    background-color: #388BFD;
}

QMenu {
    background-color: #161B22;
    color: #E6EDF3;
    border: 1px solid #30363D;
    border-radius: 6px;
    padding: 4px;
}

QMenu::item {
    padding: 6px 24px 6px 12px;
    border-radius: 4px;
}

QMenu::item:selected {
    background-color: #1F6FEB;
    color: #FFFFFF;
}

QCheckBox {
    color: #E6EDF3;
    spacing: 8px;
}

QCheckBox::indicator {
    width: 18px;
    height: 18px;
    border-radius: 4px;
    border: 1px solid #30363D;
    background-color: #0D1117;
}

QCheckBox::indicator:checked {
    background-color: #1F6FEB;
    border-color: #388BFD;
}
"""
