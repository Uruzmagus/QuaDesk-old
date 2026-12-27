# -*- coding: utf-8 -*-
"""Окно «Подключение к сети» после установки: шаги настройки Tailscale с живой проверкой каждого."""

import threading

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout

from src.common.lang import tr
from src.common import tailscale_setup as ts


class NetworkDialog(QDialog):
    sig_state = pyqtSignal(dict)
    sig_progress = pyqtSignal(int, str)
    sig_finished = pyqtSignal(str, str)

    def __init__(self, mode: str, state: dict, auto_install: bool = False, parent=None):
        super().__init__(parent)
        self.mode, self.state, self.busy, self.reading = mode, state, "", False
        self.setWindowTitle(tr("QuaDesk: подключение к сети"))
        self.setFixedWidth(620)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 18)
        layout.setSpacing(10)
        title = QLabel(tr("Осталось подключить этот ПК к сети"))
        title.setStyleSheet("font-size: 18px; font-weight: 800;")
        layout.addWidget(title)
        self.rows = {}
        for number, step in enumerate(ts.steps(state, mode), 1):
            card = QFrame()
            card.setObjectName("StepCard")
            card.setStyleSheet("QFrame#StepCard { background: #161B22; border: 1px solid #30363D; border-radius: 8px; }")
            row = QHBoxLayout(card)
            row.setContentsMargins(14, 10, 14, 10)
            mark = QLabel(str(number))
            mark.setFixedWidth(26)
            mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
            col = QVBoxLayout()
            col.setSpacing(3)
            head, text = QLabel(step["title"]), QLabel()
            head.setStyleSheet("font-size: 14px; font-weight: 700;")
            text.setStyleSheet("color: #8B949E; font-size: 12px;")
            text.setWordWrap(True)
            text.setMinimumHeight(34)
            col.addWidget(head)
            col.addWidget(text)
            button = QPushButton(step["button"])
            button.setFixedWidth(110)
            button.clicked.connect(lambda _=False, key=step["key"]: self.run(key))
            row.addWidget(mark)
            row.addLayout(col, 1)
            row.addWidget(button)
            layout.addWidget(card)
            self.rows[step["key"]] = (number, mark, text, button)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setOpenExternalLinks(True)
        self.status.setMinimumHeight(34)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(16)
        hint = QLabel(ts.next_hint(mode))
        hint.setWordWrap(True)
        layout.addWidget(self.status)
        layout.addWidget(self.bar)
        layout.addWidget(hint)
        bottom = QHBoxLayout()
        self.close_btn = QPushButton()
        self.close_btn.setMinimumWidth(130)
        self.close_btn.clicked.connect(self.close)
        bottom.addStretch(1)
        bottom.addWidget(self.close_btn)
        layout.addLayout(bottom)
        self.sig_state.connect(self._on_state)
        self.sig_progress.connect(self._on_progress)
        self.sig_finished.connect(self._on_finished)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(3000)
        self._render()
        if auto_install and not state["installed"]:
            QTimer.singleShot(0, lambda: self.run("install"))

    def _render(self):
        steps = ts.steps(self.state, self.mode)
        current = next((s["key"] for s in steps if not s["done"]), "")
        for s in steps:
            number, mark, text, button = self.rows[s["key"]]
            mark.setText("✓" if s["done"] else str(number))
            mark.setStyleSheet("font-size: 18px; font-weight: 800; color: %s;" % ("#3FB950" if s["done"] else "#8B949E"))
            text.setText(s["text"])
            button.setVisible(not s["done"])
            button.setEnabled(s["ready"] and not self.busy)
            name = "PrimaryButton" if s["key"] == current and not self.busy else ""
            if button.objectName() != name:
                button.setObjectName(name)
                button.style().unpolish(button)
                button.style().polish(button)
        self.bar.setVisible(self.busy == "install")
        self.close_btn.setText(tr("Готово") if not current else tr("Настрою позже"))

    def refresh(self):
        if not self.reading:
            self.reading = True
            threading.Thread(target=lambda: self.sig_state.emit(ts.read_state()), daemon=True).start()

    def run(self, key: str):
        if self.busy:
            return
        self.busy = key
        self.status.setText("")
        self._render()

        def work():
            error = ""
            try:
                ts.run_step(key, self.sig_progress.emit)
            except Exception as e:
                error = str(e) or type(e).__name__
            self.sig_finished.emit(key, error)
        threading.Thread(target=work, daemon=True).start()

    def _on_state(self, state: dict):
        self.reading = False
        if state["installed"] and not self.state["installed"] and not self.busy:
            self.status.setText("")  # поставили вручную после неудачной загрузки
        self.state = state
        self._render()

    def _on_progress(self, value: int, text: str):
        self.bar.setValue(value)
        self.status.setText(text)

    def _on_finished(self, key: str, error: str):
        self.busy = ""
        if error and key == "install":
            error += tr('. Можно <a style="color:#58A6FF" href="%s">скачать вручную</a>.') % ts.DOWNLOAD_PAGE
        self.status.setText(error)
        self._render()
        self.refresh()

    def closeEvent(self, event):
        self.timer.stop()
        super().closeEvent(event)
