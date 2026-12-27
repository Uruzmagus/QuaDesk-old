# -*- coding: utf-8 -*-
"""Пароли агентов в Центре. На диске зашифрованы DPAPI: прочитать их может только этот пользователь Windows."""

import base64
import json

import win32crypt
from PyQt6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QLabel, QLineEdit, QVBoxLayout

from src.common.lang import tr
from src.common import auth
from src.common.config import get_app_data_dir

ANY = "*"  # пароль для всех ПК, у которых нет своего
_session: dict = {}  # пароли, которые просили не запоминать


def _file():
    return get_app_data_dir() / "passwords.json"


def _load() -> dict:
    try:
        data = json.loads(_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def get(peer_id: str) -> str:
    for name in (peer_id, ANY):
        if name in _session:
            return _session[name]
        blob = _load().get(name)
        if blob:
            try:
                return win32crypt.CryptUnprotectData(base64.b64decode(blob), None, None, None, 0)[1].decode("utf-8")
            except Exception:  # файл перенесли с другого ПК
                continue
    return ""


def put(peer_id: str, password: str, remember: bool) -> None:
    _session[peer_id] = password
    data = _load()
    data.pop(peer_id, None)
    if remember:
        blob = win32crypt.CryptProtectData(password.encode("utf-8"), "QuaDesk", None, None, None, 0)
        data[peer_id] = base64.b64encode(blob).decode("ascii")
    _file().write_text(json.dumps(data, indent=2), encoding="utf-8")


def install() -> None:
    auth.password_for = get


class PasswordDialog(QDialog):
    def __init__(self, name: str, reason: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Пароль"))
        self.setMinimumWidth(380)
        layout = QVBoxLayout(self)
        text = QLabel(tr("Неверный пароль для «{0}». Попробуйте ещё раз:").format(name) if reason == "wrong"
                      else tr("Введите пароль для «{0}»:").format(name))
        text.setWordWrap(True)
        self.edit = QLineEdit()
        self.edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.remember = QCheckBox(tr("Запомнить на этом ПК"))
        self.remember.setChecked(True)
        self.everywhere = QCheckBox(tr("Подставлять и для остальных моих ПК"))
        self.everywhere.setToolTip(tr("Включайте, если на всех ваших компьютерах задан один пароль"))
        buttons = QDialogButtonBox()
        buttons.addButton(tr("Войти"), QDialogButtonBox.ButtonRole.AcceptRole)
        buttons.addButton(tr("Отмена"), QDialogButtonBox.ButtonRole.RejectRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        for w in (text, self.edit, self.remember, self.everywhere, buttons):
            layout.addWidget(w)
