# -*- coding: utf-8 -*-
"""Действия сразу над многими ПК: команды, обновление агентов, включение по сети."""

import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QFontDatabase, QTextCursor
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
    QPlainTextEdit, QPushButton, QTabWidget, QVBoxLayout,
)

from src.common.lang import tr
from src.common import transfer
from src.common.config import APP_VERSION, DEFAULT_PORT, get_app_data_dir
from src.common.protocol import recv_packet, send_packet
from src.common.tailscale import probe_agent, probe_via_bridge

# ------------------------------------------------------------ известные ПК


def _known_file() -> Path:
    return get_app_data_dir() / "known_peers.json"


def load_known() -> dict:
    try:
        data = json.loads(_known_file().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def remember_peer(peer_id: str, info: dict) -> None:
    """Запоминает MAC-адреса, чтобы потом включать ПК по сети."""
    macs = info.get("macs") or []
    known = load_known()
    if macs and known.get(peer_id, {}).get("macs") != macs:
        known[peer_id] = {"hostname": info.get("hostname", ""), "macs": macs}
        try:
            _known_file().write_text(json.dumps(known, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass


def node_route(node) -> dict:
    return {"ip": node.ip, "port": DEFAULT_PORT, "bridge_ip": node.bridge_ip, "bridge_port": DEFAULT_PORT}


def probe_node(node):
    if node.bridge_ip:
        return probe_via_bridge(node.bridge_ip, node.ip)
    return probe_agent(node.ip, timeout=3)


def wake(macs: list, helpers: list) -> int:
    """
    Пакет включения не проходит через Tailscale, поэтому его рассылают
    и этот ПК, и все включённые агенты: кто-то из них стоит в той же сети.
    """
    from src.client.ops import send_wol
    count = sum(1 for m in macs if send_wol(m))

    def ask(node):
        try:
            with transfer.open_agent_socket(node_route(node), timeout=3) as sock:
                for mac in macs:
                    if not send_packet(sock, {"type": "wol", "mac": mac}):
                        return 0
                sock.settimeout(4)
                reply = recv_packet(sock)
                return int(bool(reply and reply[0].get("type") == "wol_sent"))
        except (transfer.LinkLost, transfer.TransferError):
            return 0

    if helpers:
        with ThreadPoolExecutor(8) as pool:
            count += sum(pool.map(ask, helpers))
    return count


# ------------------------------------------------------- команды на все ПК

class _Signals(QObject):
    output = pyqtSignal(int, str)
    finished = pyqtSignal(int, str)


class CommandDialog(QDialog):
    """Одна команда на выбранных ПК, вывод каждого - на своей вкладке."""

    def __init__(self, nodes: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Команда на все ПК"))
        self.resize(820, 520)
        self.nodes = nodes
        self._socks: dict = {}
        self._signals = _Signals()
        self._signals.output.connect(self._on_output)
        self._signals.finished.connect(self._on_finished)

        layout = QVBoxLayout(self)
        row = QHBoxLayout()
        self.checks = []
        for node in nodes:
            box = QCheckBox(node.hostname)
            box.setChecked(not node.is_self)
            row.addWidget(box)
            self.checks.append(box)
        row.addStretch(1)
        layout.addLayout(row)
        row = QHBoxLayout()
        self.shell = QComboBox()
        self.shell.addItem("cmd", "cmd")
        self.shell.addItem("PowerShell", "powershell")
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(tr("Например: ipconfig /all"))
        self.edit.returnPressed.connect(self._run)
        self.btn = QPushButton(tr("Выполнить"))
        self.btn.setObjectName("AccentButton")
        self.btn.setAutoDefault(False)
        self.btn.clicked.connect(self._run)
        row.addWidget(self.shell)
        row.addWidget(self.edit, 1)
        row.addWidget(self.btn)
        layout.addLayout(row)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self.views: dict = {}

    def _run(self):
        if self._socks:
            self._stop()
            return
        command = self.edit.text().strip()
        chosen = [i for i, box in enumerate(self.checks) if box.isChecked()]
        if not command or not chosen:
            return
        self.tabs.clear()
        self.views.clear()
        for i in chosen:
            view = QPlainTextEdit()
            view.setReadOnly(True)
            view.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
            self.views[i] = view
            self.tabs.addTab(view, "… " + self.nodes[i].hostname)
            self._socks[i] = None
        self.btn.setText(tr("Остановить"))
        for i in chosen:
            threading.Thread(target=self._worker, args=(i, command, self.shell.currentData()), daemon=True).start()

    def _worker(self, index: int, command: str, shell: str):
        result = tr("связь прервана")
        try:
            with transfer.open_agent_socket(node_route(self.nodes[index])) as sock:
                sock.settimeout(None)
                self._socks[index] = sock
                send_packet(sock, {"type": "exec", "command": command, "shell": shell, "timeout": 600})
                while True:
                    pkt = recv_packet(sock)
                    if pkt is None:
                        break
                    header = pkt[0]
                    if header["type"] == "exec_out":
                        self._signals.output.emit(index, header["text"])
                    elif header["type"] == "exec_end":
                        result = {"timeout": tr("остановлена через 10 минут"), "cancel": tr("остановлена")}.get(
                            header.get("reason"), "" if header["code"] == 0 else tr("код {0}").format(header['code']))
                        break
                    elif header["type"] == "error":
                        result = header.get("message", tr("ошибка"))
                        break
        except (transfer.LinkLost, transfer.TransferError, OSError) as e:
            result = str(e)
        self._signals.finished.emit(index, result)

    def _on_output(self, index: int, text: str):
        view = self.views.get(index)
        if view:
            view.moveCursor(QTextCursor.MoveOperation.End)
            view.insertPlainText(text.replace("\r\n", "\n"))
            view.moveCursor(QTextCursor.MoveOperation.End)

    def _on_finished(self, index: int, error: str):
        self._socks.pop(index, None)
        view = self.views.get(index)
        if view:
            tab = self.tabs.indexOf(view)
            self.tabs.setTabText(tab, ("✕ " if error else "✓ ") + self.nodes[index].hostname)
            if error:
                view.appendPlainText(f"— {error}")
        if not self._socks:
            self.btn.setText(tr("Выполнить"))

    def _stop(self):
        for sock in list(self._socks.values()):
            if sock is not None:
                send_packet(sock, {"type": "cancel"})

    def done(self, code):
        self._stop()
        super().done(code)


# --------------------------------------------------------- обновление агентов

def find_packages() -> dict:
    """Пакеты обновления лежат рядом с Центром: agents/agent-win10.zip и agent-win7.zip."""
    base = Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[2] / "dist"
    out = {}
    for flavor in ("win10", "win7"):
        path = base / "agents" / f"agent-{flavor}.zip"
        if path.is_file():
            out[flavor] = path
    return out


def _version(text: str) -> tuple:
    return tuple(int(p) if p.isdigit() else 0 for p in str(text).split("."))


class UpdateDialog(QDialog):
    def __init__(self, nodes: list, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("Обновление агентов до {0}").format(APP_VERSION))
        self.resize(560, 380)
        self.nodes = nodes
        self.packages = find_packages()
        self._signals = _Signals()
        self._signals.output.connect(lambda i, t: self._set(i, t))
        self._signals.finished.connect(self._on_probe)
        layout = QVBoxLayout(self)
        note = QLabel(tr("Во время обновления связь с ПК прервётся примерно на полминуты.") if self.packages else
                      tr("Пакеты обновления не найдены рядом с программой (папка agents)."))
        note.setWordWrap(True)
        layout.addWidget(note)
        self.list = QListWidget()
        layout.addWidget(self.list, 1)
        self.btn = QPushButton(tr("Обновить отмеченные"))
        self.btn.setObjectName("AccentButton")
        self.btn.clicked.connect(self._start)
        layout.addWidget(self.btn, 0, Qt.AlignmentFlag.AlignRight)
        self.infos: dict = {}
        for i, node in enumerate(nodes):
            self.list.addItem(QListWidgetItem(tr("{0} — проверяю…").format(node.hostname)))
            threading.Thread(target=self._probe, args=(i,), daemon=True).start()

    def _set(self, index: int, text: str):
        self.list.item(index).setText(f"{self.nodes[index].hostname} — {text}")

    def _probe(self, index: int):
        self.infos[index] = probe_node(self.nodes[index]) or {}
        self._signals.finished.emit(index, "")

    def _on_probe(self, index: int, _):
        info = self.infos[index]
        item = self.list.item(index)
        version = info.get("version", "1.x")
        if not info:
            self._set(index, tr("не отвечает"))
        elif info.get("product") != "quadesk" or "update" not in (info.get("features") or ()):
            self._set(index, tr("другая программа: один раз поставьте установщик вручную"))
        elif info.get("flavor") not in self.packages:
            self._set(index, tr("{0}, нет пакета для этой Windows").format(version))
        else:
            new = _version(version) < _version(APP_VERSION)
            self._set(index, f"{version}" + ("" if new else tr(", уже новая")))
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if new else Qt.CheckState.Unchecked)

    def _start(self):
        for i in range(self.list.count()):
            item = self.list.item(i)
            if item.flags() & Qt.ItemFlag.ItemIsUserCheckable and item.checkState() == Qt.CheckState.Checked:
                item.setCheckState(Qt.CheckState.Unchecked)
                threading.Thread(target=self._update, args=(i,), daemon=True).start()

    def _update(self, index: int):
        say = lambda text: self._signals.output.emit(index, text)
        node = self.nodes[index]
        try:
            package = self.packages[self.infos[index]["flavor"]]
            with transfer.open_agent_socket(node_route(node)) as sock:
                transfer._send(sock, {"type": "update"})
                transfer._recv(sock, "update_ready")
                transfer.send_path(sock, package, {},
                                   lambda a, b: say(tr("отправка {0}%").format(a * 100 // max(1, b))))
                sock.settimeout(120)
                version = transfer._recv(sock, "update_ok")[0]["version"]
        except (transfer.LinkLost, transfer.TransferError, OSError) as e:
            say(tr("не удалось: {0}").format(e))
            return
        say(tr("перезапускается…"))
        # Не верим на слово: ждём, пока новая версия ответит сама
        waiter = threading.Event()
        for _ in range(30):
            waiter.wait(4)
            info = probe_node(node)
            if info and info.get("version") == version:
                say(tr("обновлён до {0}").format(version))
                return
        say(tr("новая версия не ответила за 2 минуты, проверьте этот ПК"))
