# -*- coding: utf-8 -*-
"""
Главное приложение QuaDesk Control Center (Центр управления всеми компьютерами сети Tailscale).
Обеспечивает:
- Автоматическое обнаружение всех ПК в сети Tailscale
- Одновременное отображение и управление до 4 рабочих столов на одном экране (Сетка 2x2, 1x2, Фокус)
- Прямой Drag-and-Drop файлов и папок между рабочими столами и проводниками любых ПК
- Единый межкомпьютерный буфер обмена (Ctrl+C / Ctrl+V между удаленными компьютерами)
- Массовую рассылку файлов сразу на все подключенные ПК
"""

import io
import os
import sys
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Optional

from PyQt6.QtCore import QEvent, QObject, QSettings, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QActionGroup, QColor, QIcon, QKeySequence, QPainter, QPixmap, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from src.common.lang import tr
from src.common.config import APP_VERSION, DARK_STYLESHEET, DEFAULT_PORT
from src.common.icon_gen import create_brand_image
from src.common.tailscale import (
    TailscaleNode,
    discover_tailscale_nodes,
    probe_agent,
    probe_via_bridge,
    remove_manual_peer,
    save_manual_peer,
    scan_via_bridge,
)
from src.common.win_shell import (
    get_clipboard_sequence_number,
    set_clipboard_files,
    set_clipboard_text,
)
from src.control.desktop_tile import DesktopTileWidget
from src.control import fleet, passwords
from src.control.keyboard_hook import GlobalKeyboardHook
from src.control.peer_connection import PeerConnection
from src.control.transfers import TransferManager

MAX_TILES = 4

# (к/с, качество, ширина; 0 - родное разрешение)
QUALITY = {
    "max": (tr("Максимум"), (60, 80, 0)),
    "normal": (tr("Обычное"), (30, 65, 1920)),
    "eco": (tr("Эконом"), (15, 45, 1280)),
}


def make_control_qicon() -> QIcon:
    img = create_brand_image(variant="control", size=128)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    pix = QPixmap()
    pix.loadFromData(buf.getvalue(), "PNG")
    return QIcon(pix)


class DiscoveryBridge(QObject):
    nodes_discovered = pyqtSignal(list)
    probe_finished = pyqtSignal(str, str, bool)  # ip, hostname, ok
    bridge_scan_finished = pyqtSignal(str, str, list, list, str)  # bridge_ip, bridge_host, hosts, subnets, err
    bridge_probe_finished = pyqtSignal(str, str, str, str, bool)  # bridge_ip, bridge_host, target_ip, target_host, ok
    smart_paste_requested = pyqtSignal()
    smart_copy_requested = pyqtSignal()
    message = pyqtSignal(str)


class QuaDeskControlWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"QuaDesk Control Center v{APP_VERSION}")
        self.setMinimumSize(900, 560)
        self.resize(1480, 900)
        self.setWindowIcon(make_control_qicon())

        passwords.install()
        self._password_queue: list = []
        self._password_open = False
        self.bridge = DiscoveryBridge()
        self.bridge.nodes_discovered.connect(self._on_nodes_discovered)
        self.bridge.probe_finished.connect(self._on_manual_probe_finished)
        self.bridge.bridge_scan_finished.connect(self._on_bridge_scan_finished)
        self.bridge.bridge_probe_finished.connect(self._on_bridge_probe_finished)
        self.bridge.smart_paste_requested.connect(self._on_smart_paste)
        self.bridge.smart_copy_requested.connect(self._on_smart_copy)

        self.bridge.message.connect(lambda m: self.status_lbl.setText(m))

        self.discovered_nodes: list[TailscaleNode] = []
        self.tiles: dict[str, DesktopTileWidget] = {}  # peer_id -> DesktopTileWidget
        self.fullscreen_tile: Optional[DesktopTileWidget] = None
        self._was_maximized = False
        self.settings = QSettings("QuaDesk", "Control")
        self.layout_mode: str = self.settings.value("layout", "grid")  # "grid" | "focus"
        self.quality_key: str = self.settings.value("quality", "max")
        if self.quality_key not in QUALITY:
            self.quality_key = "max"
        self.broadcast = False
        self.transfers = TransferManager()
        self.transfers.finished.connect(self._on_transfer_finished)
        self.transfers.clipboard_file_ready.connect(self._on_clipboard_file_ready)
        self.global_clipboard: dict = {}
        self._clipboard_batches: dict[str, dict] = {}
        self.active_tile: Optional[DesktopTileWidget] = None
        self._local_input_focused: bool = False
        self._window_active: bool = False
        self._main_hwnd: int = 0

        app_inst = QApplication.instance()
        if app_inst is not None:
            app_inst.focusChanged.connect(self._on_app_focus_changed)

        self._build_ui()
        self.refresh_tailscale_nodes(auto_connect_first_time=True)
        shortcut = QShortcut(QKeySequence(Qt.Key.Key_F3), self)
        shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
        shortcut.setAutoRepeat(False)
        shortcut.activated.connect(self.toggle_fullscreen)
        self._transfer_timer = QTimer(self)
        self._transfer_timer.timeout.connect(self._refresh_transfers)
        self._transfer_timer.start(400)

        # Глобальный перехватчик клавиш AnyDesk-style (устанавливается ТОЛЬКО пока активно окно QuaDesk!)
        self.keyboard_hook = GlobalKeyboardHook(
            target_hwnd_fn=lambda: self._main_hwnd,
            is_capture_active_fn=self._is_keyboard_capture_active,
            on_key_event_fn=self._on_hook_key_event,
            on_ctrl_c_fn=self.bridge.smart_copy_requested.emit,
            on_ctrl_v_fn=self.bridge.smart_paste_requested.emit,
            on_combo_fn=self._on_hook_combo,
        )
        self.keyboard_hook.start()

    def _build_ui(self):
        root = QWidget()
        root.setObjectName("RootWidget")
        self.setCentralWidget(root)
        main_vbox = QVBoxLayout(root)
        main_vbox.setContentsMargins(6, 6, 6, 4)
        main_vbox.setSpacing(4)
        self.main_vbox = main_vbox

        body_splitter = QSplitter(Qt.Orientation.Horizontal)

        # Слева - только список компьютеров; редкие действия собраны в меню «☰»
        sidebar = self.sidebar = QFrame()
        sidebar.setMinimumWidth(170)
        sidebar.setMaximumWidth(320)
        sidebar.setStyleSheet("QFrame { background-color: #161B22; border: none; border-radius: 8px; }")
        sb_layout = QVBoxLayout(sidebar)
        sb_layout.setContentsMargins(8, 6, 8, 8)
        sb_layout.setSpacing(6)

        sb_header = QHBoxLayout()
        sb_header.setSpacing(2)
        sb_title = QLabel(tr("Компьютеры"))
        sb_title.setStyleSheet("font-weight: 700; font-size: 12px; color: #FFFFFF;")
        small = DesktopTileWidget._small_button
        self.btn_refresh_ts = small("⟳", tr("Обновить список"))
        self.btn_refresh_ts.clicked.connect(lambda: self.refresh_tailscale_nodes(False))
        self.btn_main_menu = small("☰", tr("Меню"))
        self.btn_main_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.btn_main_menu.setMenu(self._build_main_menu())
        sb_header.addWidget(sb_title)
        sb_header.addStretch(1)
        sb_header.addWidget(self.btn_refresh_ts)
        sb_header.addWidget(self.btn_main_menu)
        sb_layout.addLayout(sb_header)

        self.nodes_list = QListWidget()
        self.nodes_list.setStyleSheet(
            "QListWidget { background: transparent; border: none; outline: none; font-size: 12px; }"
            "QListWidget::item { padding: 5px 4px; border-radius: 5px; }"
            "QListWidget::item:hover { background: #21262D; }"
            "QListWidget::item:selected { background: #1F3A5F; color: #FFFFFF; }")
        self.nodes_list.itemDoubleClicked.connect(self._on_node_item_double_clicked)
        self.nodes_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.nodes_list.customContextMenuRequested.connect(self._show_nodes_context_menu)
        sb_layout.addWidget(self.nodes_list, 1)

        self.manual_ip_edit = QLineEdit()
        self.manual_ip_edit.setStyleSheet("QLineEdit { padding: 3px 8px; font-size: 12px; }")
        self.manual_ip_edit.setPlaceholderText(tr("IP-адрес и Enter"))
        self.manual_ip_edit.setToolTip(tr("IP компьютера, а через ПК-мост: локальный_IP@IP_моста"))
        self.manual_ip_edit.returnPressed.connect(self._connect_manual_ip)
        sb_layout.addWidget(self.manual_ip_edit)

        body_splitter.addWidget(sidebar)

        # Правая рабочая панель — Сетка рабочих столов (до 4 компьютеров одновременно)
        self.workspace_container = QFrame()
        self.workspace_container.setObjectName("Workspace")
        self.workspace_container.setStyleSheet(
            "QFrame#Workspace { background-color: #090D11; border: none; border-radius: 8px; }"
        )
        self.grid_layout = QGridLayout(self.workspace_container)
        self.grid_layout.setContentsMargins(0, 0, 0, 0)
        self.grid_layout.setSpacing(5)

        # Заглушка, когда еще не выбран ни один ПК
        self.empty_placeholder = QLabel(
            tr("Дважды щёлкните компьютер в списке слева\n\nF3 — удалённый экран на весь монитор")
        )
        self.empty_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_placeholder.setStyleSheet("color: #8B949E; font-size: 15px; border: none;")
        self.grid_layout.addWidget(self.empty_placeholder, 0, 0)

        body_splitter.addWidget(self.workspace_container)
        body_splitter.setStretchFactor(0, 0)
        body_splitter.setStretchFactor(1, 1)
        body_splitter.setSizes([200, 1280])
        body_splitter.setHandleWidth(4)

        main_vbox.addWidget(body_splitter, 1)

        # 3. Нижняя строка состояния и прогресс передачи файлов
        self.footer = QWidget()
        footer = QHBoxLayout(self.footer)
        footer.setContentsMargins(4, 0, 4, 0)
        self.status_lbl = QLabel("")
        self.status_lbl.setStyleSheet("color: #8B949E; font-size: 11px;")
        self.transfer_lbl = QLabel("")
        self.transfer_lbl.setStyleSheet("color: #C9D1D9; font-size: 11px;")
        self.transfer_bar = QProgressBar()
        self.transfer_bar.setFixedSize(150, 14)
        self.transfer_cancel = small("✕", tr("Отменить передачи"))
        self.transfer_cancel.clicked.connect(self.transfers.cancel_all)
        footer.addWidget(self.status_lbl, 1)
        for w in (self.transfer_lbl, self.transfer_bar, self.transfer_cancel):
            w.setVisible(False)
            footer.addWidget(w)
        main_vbox.addWidget(self.footer)

    def _build_main_menu(self) -> QMenu:
        menu = QMenu(self)

        def add(parent, text, slot):
            act = QAction(text, self)
            act.triggered.connect(lambda *_: slot())
            parent.addAction(act)
            return act

        def choice(title, options, current, slot):
            sub = menu.addMenu(title)
            group = QActionGroup(self)
            for key, text in options:
                act = add(sub, text, lambda k=key: slot(k))
                act.setCheckable(True)
                act.setChecked(key == current)
                group.addAction(act)

        add(menu, tr("Подключить все (до 4)"), self.connect_all_available)
        choice(tr("Качество"), [(k, v[0]) for k, v in QUALITY.items()], self.quality_key, self._set_quality)
        choice(tr("Раскладка"), [("grid", tr("Сетка")), ("focus", tr("Один крупный"))], self.layout_mode, self._set_layout_mode)
        menu.addSeparator()
        add(menu, tr("Отправить файл на все ПК…"), self._broadcast_file_to_all)
        add(menu, tr("Команда на все ПК…"), self._open_commands)
        self.act_broadcast = QAction(tr("Мышь и клавиатура на все ПК"), self)
        self.act_broadcast.setCheckable(True)
        self.act_broadcast.toggled.connect(self._set_broadcast)
        menu.addAction(self.act_broadcast)
        menu.addSeparator()
        add(menu, tr("Обновить агентов…"), self._open_updates)
        return menu

    def _set_quality(self, key: str):
        self.quality_key = key
        self.settings.setValue("quality", key)
        self._apply_stream_preset()

    def _set_broadcast(self, on: bool):
        self.broadcast = on
        for tile in self.tiles.values():
            tile.canvas.update()
        self.status_lbl.setText(tr("Ввод идёт на все открытые ПК") if on else tr("Ввод идёт на один ПК"))

    def _broadcast_targets(self) -> Optional[list]:
        if not self.broadcast or len(self.tiles) < 2:
            return None
        return [t.peer for t in self.tiles.values() if t.peer.is_connected and t.input_enabled]

    def _online_nodes(self) -> list:
        return [n for n in self.discovered_nodes if n.agent_online]

    def _open_commands(self):
        fleet.CommandDialog(self._online_nodes(), self).exec()

    def _open_updates(self):
        fleet.UpdateDialog(self._online_nodes(), self).exec()

    # --- Полный экран (F3) ---
    def toggle_fullscreen(self, tile: Optional[DesktopTileWidget] = None):
        if QApplication.activeModalWidget() is not None:
            return
        if self.fullscreen_tile is not None:
            self._leave_fullscreen()
            return
        tile = tile or self.active_tile or next(iter(self.tiles.values()), None)
        if tile is None:
            return
        self._was_maximized = self.isMaximized()
        self.fullscreen_tile = tile
        self.sidebar.setVisible(False)
        self.footer.setVisible(False)
        self.main_vbox.setContentsMargins(0, 0, 0, 0)
        self.main_vbox.setSpacing(0)
        tile.set_fullscreen(True)
        self._rebuild_grid()
        self.showFullScreen()
        self._set_active_tile(tile, force_update=True)

    def _leave_fullscreen(self):
        tile, self.fullscreen_tile = self.fullscreen_tile, None
        if tile is None:
            return
        self.sidebar.setVisible(True)
        self.footer.setVisible(True)
        self.main_vbox.setContentsMargins(6, 6, 6, 4)
        self.main_vbox.setSpacing(4)
        tile.set_fullscreen(False)
        self.showMaximized() if self._was_maximized else self.showNormal()
        self._rebuild_grid()
        self._set_active_tile(tile, force_update=True)
        tile.canvas.setFocus()

    # --- Обнаружение узлов Tailscale ---
    def refresh_tailscale_nodes(self, auto_connect_first_time: bool = False):
        self._auto_connect_pending = auto_connect_first_time
        self.btn_refresh_ts.setEnabled(False)
        self.status_lbl.setText(tr("Ищу компьютеры…"))

        def _worker():
            nodes = discover_tailscale_nodes(port=DEFAULT_PORT, include_self=True)
            self.bridge.nodes_discovered.emit(nodes)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_nodes_discovered(self, nodes: list[TailscaleNode]):
        self.btn_refresh_ts.setEnabled(True)
        self.discovered_nodes = nodes
        self.nodes_list.clear()

        active_agents = 0
        for n in nodes:
            if n.agent_online:
                active_agents += 1
                color, state = "#3FB950", tr("готов")
            elif n.online:
                color, state = "#D29922", tr("нет агента")
            else:
                color, state = "#6E7681", tr("выключен")
            text = n.hostname + (tr("  (этот ПК)") if n.is_self else "")
            item = QListWidgetItem(self._dot_icon(color), text)
            via = tr(" через {0}").format(n.bridge_hostname or n.bridge_ip) if n.bridge_ip else ""
            item.setToolTip(f"{n.ip}{via}\n{state}")
            item.setData(Qt.ItemDataRole.UserRole, n.ip)
            item.setData(Qt.ItemDataRole.UserRole + 1, n.hostname)
            item.setData(Qt.ItemDataRole.UserRole + 2, n.agent_online)
            item.setData(Qt.ItemDataRole.UserRole + 3, n.is_manual)
            item.setData(Qt.ItemDataRole.UserRole + 4, n.bridge_ip)
            item.setData(Qt.ItemDataRole.UserRole + 5, n.bridge_hostname)
            item.setData(Qt.ItemDataRole.UserRole + 6, n.supports_bridge)
            self.nodes_list.addItem(item)

        self.status_lbl.setText(
            tr("Готовы к подключению: {0} из {1}").format(active_agents, len(nodes))
        )

        if self._auto_connect_pending:
            self._auto_connect_pending = False
            # Автоматически подключаем удаленные узлы с запущенным агентом (до 4 шт.)
            remote_ready = [n for n in nodes if n.agent_online and not n.is_self]
            for n in remote_ready[:MAX_TILES]:
                self.add_or_focus_peer(
                    n.hostname,
                    n.ip,
                    bridge_ip=n.bridge_ip,
                    bridge_hostname=n.bridge_hostname,
                )

    @staticmethod
    def _dot_icon(color: str) -> QIcon:
        pix = QPixmap(16, 16)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(color))
        painter.drawEllipse(4, 4, 8, 8)
        painter.end()
        return QIcon(pix)

    def _wake_node(self, hostname: str, macs: list):
        helpers = [n for n in self._online_nodes() if not n.is_self]
        self.status_lbl.setText(tr("Включаю {0}…").format(hostname))

        def work():
            count = fleet.wake(macs, helpers)
            self.bridge.message.emit(
                tr("Сигнал включения для {0} отправлен с {1} ПК. Обычно загрузка занимает около минуты.").format(hostname, count)
                if count else tr("Сигнал включения отправить не удалось"))

        threading.Thread(target=work, daemon=True).start()

    def _on_node_item_double_clicked(self, item: QListWidgetItem):
        ip = item.data(Qt.ItemDataRole.UserRole)
        hostname = item.data(Qt.ItemDataRole.UserRole + 1)
        bridge_ip = item.data(Qt.ItemDataRole.UserRole + 4) or ""
        bridge_hostname = item.data(Qt.ItemDataRole.UserRole + 5) or ""
        if ip:
            self.add_or_focus_peer(
                hostname,
                ip,
                bridge_ip=bridge_ip,
                bridge_hostname=bridge_hostname,
            )

    def _show_nodes_context_menu(self, pos):
        item = self.nodes_list.itemAt(pos)
        if not item:
            return
        ip = item.data(Qt.ItemDataRole.UserRole)
        hostname = item.data(Qt.ItemDataRole.UserRole + 1)
        agent_online = bool(item.data(Qt.ItemDataRole.UserRole + 2))
        is_manual = bool(item.data(Qt.ItemDataRole.UserRole + 3))
        bridge_ip = item.data(Qt.ItemDataRole.UserRole + 4) or ""
        bridge_hostname = item.data(Qt.ItemDataRole.UserRole + 5) or ""

        menu = QMenu(self)
        act_connect = menu.addAction(tr("Подключить"))
        peer_id = f"{ip}@{bridge_ip}" if bridge_ip else ip
        macs = (fleet.load_known().get(peer_id) or {}).get("macs") or []
        act_wake = menu.addAction(tr("Включить по сети")) if macs and not agent_online else None

        act_scan_lan = None
        act_add_via_bridge = None
        if not bridge_ip:
            menu.addSeparator()
            act_scan_lan = menu.addAction(tr("Найти ПК в его локальной сети"))
            act_add_via_bridge = menu.addAction(tr("Подключить IP через этот ПК…"))
            if not agent_online:
                act_scan_lan.setEnabled(False)
                act_add_via_bridge.setEnabled(False)

        act_remove = None
        if is_manual:
            menu.addSeparator()
            act_remove = menu.addAction(tr("Удалить из списка"))

        chosen = menu.exec(self.nodes_list.viewport().mapToGlobal(pos))
        if chosen == act_connect and ip:
            self.add_or_focus_peer(
                hostname,
                ip,
                bridge_ip=bridge_ip,
                bridge_hostname=bridge_hostname,
            )
        elif act_wake is not None and chosen == act_wake:
            self._wake_node(hostname, macs)
        elif act_scan_lan is not None and chosen == act_scan_lan and ip:
            self._scan_lan_through_bridge(ip, hostname)
        elif act_add_via_bridge is not None and chosen == act_add_via_bridge and ip:
            target_ip, ok = QInputDialog.getText(
                self,
                tr("Подключение через мост {0}").format(hostname),
                tr("Введите локальный IP компьютера в сети за {0} ({1}):").format(hostname, ip),
            )
            if ok and target_ip.strip():
                self._probe_and_add_bridged_peer(ip, hostname, target_ip.strip())
        elif act_remove is not None and chosen == act_remove and ip:
            remove_manual_peer(ip, bridge_ip=bridge_ip)
            self.refresh_tailscale_nodes(False)

    def connect_all_available(self):
        ready = [n for n in self.discovered_nodes if n.agent_online and not n.is_self]
        if not ready:
            # Если удаленных пока нет, но локальный агент запущен — можно подключить его для проверки
            ready = [n for n in self.discovered_nodes if n.agent_online]
        if not ready:
            QMessageBox.information(
                self,
                tr("Нет активных агентов"),
                tr("Ни на одном компьютере в сети Tailscale пока не обнаружен запущенный QuaDesk Client.\n\n"
                "Установите и запустите QuaDesk-Client-Setup.exe на управляемых компьютерах, затем нажмите «Обновить»."),
            )
            return
        for n in ready[:MAX_TILES]:
            self.add_or_focus_peer(
                n.hostname,
                n.ip,
                bridge_ip=n.bridge_ip,
                bridge_hostname=n.bridge_hostname,
            )

    def _scan_lan_through_bridge(self, bridge_ip: str, bridge_hostname: str):
        self.status_lbl.setText(
            tr("Сканирование локальной сети за мостом {0} ({1})...").format(bridge_hostname, bridge_ip)
        )

        def _worker():
            hosts, subnets, err = scan_via_bridge(bridge_ip, port=DEFAULT_PORT, timeout=15.0)
            self.bridge.bridge_scan_finished.emit(bridge_ip, bridge_hostname, hosts, subnets, err)

        threading.Thread(target=_worker, daemon=True).start()

    def _on_bridge_scan_finished(
        self,
        bridge_ip: str,
        bridge_hostname: str,
        hosts: list,
        subnets: list,
        err: str,
    ):
        if err:
            self.status_lbl.setText(f"⚠ {err}")
            QMessageBox.warning(
                self,
                tr("Не удалось просканировать сеть за мостом"),
                tr("Мост: {0} ({1})\n\n{2}").format(bridge_hostname, bridge_ip, err),
            )
            return

        subnets_txt = ", ".join(subnets) if subnets else tr("не определены")
        if not hosts:
            self.status_lbl.setText(tr("За мостом {0} агентов QuaDesk не найдено.").format(bridge_hostname))
            QMessageBox.information(
                self,
                tr("Клиенты не найдены"),
                tr("В локальной сети за {0} ({1}) (подсети: {2}) не обнаружено запущенных QuaDesk Client на порту {3}.\n\nУбедитесь, что на нужных ПК установлен и запущен QuaDesk Client, или добавьте адрес вручную через ПКМ → «Подключить IP через этот мост...».").format(bridge_hostname, bridge_ip, subnets_txt, DEFAULT_PORT),
            )
            return

        lines = []
        for h in hosts:
            hip = str(h.get("ip", "")).strip()
            hname = str(h.get("hostname") or hip).strip()
            if hip:
                save_manual_peer(hip, hname, bridge_ip=bridge_ip, bridge_hostname=bridge_hostname)
                lines.append(f"• {hname} ({hip})")

        self.refresh_tailscale_nodes(False)
        ans = QMessageBox.question(
            self,
            tr("Найдены ПК за мостом {0}").format(bridge_hostname),
            tr("Обнаружены компьютеры с QuaDesk Client и сохранены в список:\n\n")
            + "\n".join(lines[:15])
            + ("\n..." if len(lines) > 15 else "")
            + tr("\n\nПодключить найденные рабочие столы прямо сейчас?"),
        )
        if ans == QMessageBox.StandardButton.Yes:
            for h in hosts:
                if len(self.tiles) >= MAX_TILES:
                    break
                hip = str(h.get("ip", "")).strip()
                hname = str(h.get("hostname") or hip).strip()
                if hip:
                    self.add_or_focus_peer(
                        hname,
                        hip,
                        bridge_ip=bridge_ip,
                        bridge_hostname=bridge_hostname,
                    )

    def _probe_and_add_bridged_peer(self, bridge_ip: str, bridge_hostname: str, target_ip: str):
        self.status_lbl.setText(
            tr("Проверка подключения к {0} через мост {1} ({2})...").format(target_ip, bridge_hostname, bridge_ip)
        )

        def _worker():
            info = probe_via_bridge(bridge_ip, target_ip, port=DEFAULT_PORT, timeout=4.5)
            host = info.get("hostname", target_ip) if info else target_ip
            self.bridge.bridge_probe_finished.emit(
                bridge_ip,
                bridge_hostname,
                target_ip,
                host,
                bool(info),
            )

        threading.Thread(target=_worker, daemon=True).start()

    def _on_bridge_probe_finished(
        self,
        bridge_ip: str,
        bridge_hostname: str,
        target_ip: str,
        target_hostname: str,
        ok: bool,
    ):
        if not ok:
            self.status_lbl.setText(
                tr("⚠ Агент {0} не ответил через мост {1} ({2})").format(target_ip, bridge_hostname, bridge_ip)
            )
            QMessageBox.warning(
                self,
                tr("Агент не отвечает через мост"),
                tr("Не удалось подключиться к {0}:{1} через мост {2} ({3}).\n\nПроверьте, что:\n• на целевом ПК {4} запущен QuaDesk Client;\n• на ПК-мосте ({5}) установлена обновлённая версия QuaDesk Client.").format(target_ip, DEFAULT_PORT, bridge_hostname, bridge_ip, target_ip, bridge_hostname),
            )
            return

        if self.manual_ip_edit.text().strip() == f"{target_ip}@{bridge_ip}":
            self.manual_ip_edit.clear()

        resolved_bhost = next(
            (n.hostname for n in self.discovered_nodes if n.ip == bridge_ip and not n.bridge_ip),
            bridge_hostname or bridge_ip,
        )
        save_manual_peer(
            target_ip,
            target_hostname,
            bridge_ip=bridge_ip,
            bridge_hostname=resolved_bhost,
        )
        self.add_or_focus_peer(
            target_hostname,
            target_ip,
            bridge_ip=bridge_ip,
            bridge_hostname=resolved_bhost,
        )
        self.refresh_tailscale_nodes(False)

    def _connect_manual_ip(self):
        ip = self.manual_ip_edit.text().strip()
        if not ip:
            return
        if "@" in ip:
            target_ip, bridge_ip = [part.strip() for part in ip.split("@", 1)]
            if target_ip and bridge_ip:
                bhost = next(
                    (n.hostname for n in self.discovered_nodes if n.ip == bridge_ip and not n.bridge_ip),
                    bridge_ip,
                )
                self._probe_and_add_bridged_peer(bridge_ip, bhost, target_ip)
                return
        self.status_lbl.setText(tr("Проверка подключения к {0}...").format(ip))

        def _probe():
            info = probe_agent(ip, port=DEFAULT_PORT, timeout=2.0)
            host = info.get("hostname", ip) if info else ip
            self.bridge.probe_finished.emit(ip, host, bool(info))

        threading.Thread(target=_probe, daemon=True).start()

    def _on_manual_probe_finished(self, ip: str, hostname: str, ok: bool):
        if not ok:
            QMessageBox.warning(
                self,
                tr("Агент не отвечает"),
                tr("Не удалось связаться с QuaDesk Client по адресу {0}:{1}.\nУбедитесь, что на том ПК запущен QuaDesk Client, открыт порт 49880 и компьютеры находятся в сети Tailscale или в одной локальной сети.").format(ip, DEFAULT_PORT),
            )
            return
        self.manual_ip_edit.clear()
        if not any(n.ip == ip and not n.is_manual for n in self.discovered_nodes):
            save_manual_peer(ip, hostname)
        self.add_or_focus_peer(hostname, ip)
        self.refresh_tailscale_nodes(False)

    # --- Управление плитками компьютеров (до 4 одновременно) ---
    def add_or_focus_peer(self, hostname: str, ip: str, bridge_ip: str = "", bridge_hostname: str = ""):
        bridge_ip = (bridge_ip or "").strip()
        bridge_hostname = (bridge_hostname or "").strip()
        peer_id = f"{ip}@{bridge_ip}" if bridge_ip else ip

        if peer_id in self.tiles:
            self.status_lbl.setText(tr("Компьютер {0} ({1}) уже открыт на экране.").format(hostname, ip))
            return

        if len(self.tiles) >= MAX_TILES:
            QMessageBox.information(
                self,
                tr("Максимум 4 компьютера"),
                tr("На экране уже открыто {0} рабочих стола.\nЗакройте одну из плиток (кнопка ✕), чтобы добавить другой компьютер.").format(MAX_TILES),
            )
            return

        fps, quality, max_w = QUALITY[self.quality_key][1]
        peer = PeerConnection(
            hostname=hostname,
            ip=ip,
            port=DEFAULT_PORT,
            bridge_ip=bridge_ip or None,
            bridge_hostname=bridge_hostname,
        )
        peer.transfer_progress_signal.connect(self._on_transfer_progress)
        peer.connected_signal.connect(lambda info, pid=peer_id: fleet.remember_peer(pid, info))
        peer.connected_signal.connect(
            lambda info: self.status_lbl.setText(tr("Подключён {0}").format(info.get('hostname', hostname))))
        peer.transfer_complete_signal.connect(self._on_transfer_complete)
        peer.clipboard_file_ready.connect(self._on_clipboard_file_ready)
        peer.error_signal.connect(self._on_peer_error)
        peer.password_needed.connect(lambda target, reason: self._ask_password(peer, target, reason))

        tile = DesktopTileWidget(
            peer=peer,
            transfers=self.transfers,
            get_global_clipboard_fn=lambda: self.global_clipboard,
            broadcast_fn=self._broadcast_targets,
            parent=self.workspace_container,
        )
        tile.request_Cross_transfer.connect(self._handle_cross_pc_transfer)
        tile.fullscreen_requested.connect(self.toggle_fullscreen)
        tile.close_tile_signal.connect(self._close_tile)
        tile.global_clipboard_updated.connect(self._on_global_clipboard_updated)
        tile.status_message_signal.connect(lambda m: self.status_lbl.setText(m))
        tile.canvas.focus_activated.connect(lambda t=tile: self._set_active_tile(t))
        tile.input_mode_changed.connect(self._sync_keyboard_hook_state)
        peer.connected_signal.connect(lambda *_: self._sync_keyboard_hook_state())

        self.tiles[peer_id] = tile
        peer.connect_to_peer(fps=fps, quality=quality, max_width=max_w)
        self._rebuild_grid()
        via_txt = tr(" через мост {0}").format(bridge_hostname or bridge_ip) if bridge_ip else ""
        self.status_lbl.setText(tr("Подключаюсь: {0}{1}").format(hostname, via_txt))

    def _close_tile(self, tile: DesktopTileWidget):
        peer_id = tile.peer.peer_id
        if self.fullscreen_tile is tile:
            self._leave_fullscreen()
        tile.peer.disconnect_from_peer()
        if getattr(self, "active_tile", None) is tile:
            self.active_tile = None
        self.tiles.pop(peer_id, None)
        tile.setParent(None)
        tile.deleteLater()
        self._rebuild_grid()

    def _set_layout_mode(self, mode: str):
        self.layout_mode = mode
        self.settings.setValue("layout", mode)
        self._rebuild_grid()

    def _apply_stream_preset(self):
        self._set_active_tile(getattr(self, "active_tile", None), force_update=True)

    def _set_active_tile(self, active: Optional[DesktopTileWidget], force_update: bool = False):
        """
        Приоритет канала: ПК, с которым вы сейчас работаете, получает полный FPS
        и четкость, а остальные экраны в сетке — экономный режим предпросмотра.
        """
        changed = (active is not self.active_tile)
        self.active_tile = active
        self._sync_keyboard_hook_state()
        if not changed and not force_update:
            return
        fps, quality, max_w = QUALITY[self.quality_key][1]
        for tile in self.tiles.values():
            if tile is self.fullscreen_tile:
                tile.peer.update_stream_settings(fps=max(fps, 30), quality=quality, max_width=max_w)
            elif self.fullscreen_tile is not None:
                tile.peer.update_stream_settings(fps=1, quality=40, max_width=640)
            elif active is None or tile is active or len(self.tiles) == 1:
                tile.peer.update_stream_settings(fps=fps, quality=quality, max_width=max_w)
            else:
                tile.peer.update_stream_settings(fps=min(fps, 15), quality=min(quality, 55), max_width=1280)

    def _rebuild_grid(self):
        # Очищаем позиции в сетке без удаления виджетов
        while self.grid_layout.count():
            item = self.grid_layout.takeAt(0)
            w = item.widget()
            if w:
                w.setVisible(False)

        # Сбрасываем коэффициенты растяжения
        for r in range(4):
            self.grid_layout.setRowStretch(r, 0)
            self.grid_layout.setColumnStretch(r, 0)

        active_tiles = list(self.tiles.values())
        if not active_tiles:
            self.empty_placeholder.setVisible(True)
            self.grid_layout.addWidget(self.empty_placeholder, 0, 0)
            return

        # Если один из экранов развернут на весь экран
        if self.fullscreen_tile in active_tiles:
            self.fullscreen_tile.setVisible(True)
            self.grid_layout.addWidget(self.fullscreen_tile, 0, 0)
            self.grid_layout.setRowStretch(0, 1)
            self.grid_layout.setColumnStretch(0, 1)
            return

        n = len(active_tiles)
        if self.layout_mode == "focus" and n >= 2:
            # 1 крупный слева + остальные справа друг под другом
            first = active_tiles[0]
            first.setVisible(True)
            self.grid_layout.addWidget(first, 0, 0, n - 1, 1)
            self.grid_layout.setColumnStretch(0, 2)
            self.grid_layout.setColumnStretch(1, 1)
            for idx, t in enumerate(active_tiles[1:]):
                t.setVisible(True)
                self.grid_layout.addWidget(t, idx, 1, 1, 1)
                self.grid_layout.setRowStretch(idx, 1)
            return

        # Классическая сетка (1 -> 1x1, 2 -> 1x2, 3 или 4 -> 2x2)
        if n == 1:
            t = active_tiles[0]
            t.setVisible(True)
            self.grid_layout.addWidget(t, 0, 0)
            self.grid_layout.setRowStretch(0, 1)
            self.grid_layout.setColumnStretch(0, 1)
        elif n == 2:
            for idx, t in enumerate(active_tiles):
                t.setVisible(True)
                self.grid_layout.addWidget(t, 0, idx)
                self.grid_layout.setColumnStretch(idx, 1)
            self.grid_layout.setRowStretch(0, 1)
        else:
            positions = [(0, 0), (0, 1), (1, 0), (1, 1)]
            for idx, t in enumerate(active_tiles[:4]):
                r, c = positions[idx]
                t.setVisible(True)
                self.grid_layout.addWidget(t, r, c)
            self.grid_layout.setRowStretch(0, 1)
            self.grid_layout.setRowStretch(1, 1)
            self.grid_layout.setColumnStretch(0, 1)
            self.grid_layout.setColumnStretch(1, 1)

    # --- Прямая пересылка файлов между компьютерами (PC 1 -> PC 2) ---
    def _handle_cross_pc_transfer(
        self,
        source_ip: str,
        remote_source_path: str,
        target_peer: PeerConnection,
        dest: dict,
    ):
        source_tile = self.tiles.get(source_ip)
        if not source_tile:
            self.status_lbl.setText(tr("Исходный узел {0} не подключен").format(source_ip))
            return

        source_peer = source_tile.peer
        if source_peer.peer_id == target_peer.peer_id and "dest_dir" not in dest:
            return

        self.transfers.cross(source_peer, remote_source_path, target_peer, dest)

    def _on_global_clipboard_updated(self, cb: dict):
        src_host = cb.get("source_hostname", "")
        src_ip = cb.get("source_ip", "")
        files = cb.get("files") or []
        text = cb.get("text") or ""

        # 1. Двусторонний буфер обмена: если на удалённом ПК скопирован ТЕКСТ —
        # сразу кладём его в локальный буфер обмена Windows (чтобы работал Ctrl+V на этом ПК!)
        if text and not files:
            set_clipboard_text(text)

        cb["local_seq"] = get_clipboard_sequence_number()
        self.global_clipboard = cb

        if files:
            names = ", ".join(f["name"] for f in files[:2])
            if len(files) > 2:
                names += f" (+{len(files) - 2})"

            # 2. Двусторонний буфер обмена для ФАЙЛОВ:
            # фоново кешируем скопированные на удалённом ПК файлы в %TEMP%\QuaDesk_Clipboard
            # и кладём их в локальный буфер Windows (CF_HDROP), чтобы можно было нажать Ctrl+V у себя!
            src_tile = self.tiles.get(src_ip)
            if src_tile and src_tile.peer and src_tile.peer.is_connected:
                valid_paths = [f.get("path", "") for f in files[:5] if f.get("path")]
                if valid_paths:
                    batch_id = uuid.uuid4().hex[:8]
                    cache_dir = Path(tempfile.gettempdir()) / "QuaDesk_Clipboard" / batch_id
                    cache_dir.mkdir(parents=True, exist_ok=True)
                    self._clipboard_batches[batch_id] = {
                        "expected": len(valid_paths),
                        "saved": [],
                        "names": names,
                        "src_host": src_host,
                    }
                    for rp in valid_paths:
                        self.transfers.download(src_tile.peer, rp, str(cache_dir), batch_id)
        elif text:
            self.status_lbl.setText(tr("Текст скопирован с {0}").format(src_host))

    def _on_clipboard_file_ready(self, batch_id: str, saved_path: str):
        batch = self._clipboard_batches.get(batch_id)
        if not batch:
            return
        batch["saved"].append(saved_path)
        if len(batch["saved"]) >= batch["expected"]:
            self._clipboard_batches.pop(batch_id, None)
            if set_clipboard_files(batch["saved"]):
                # Обновляем local_seq сразу после записи в локальный буфер,
                # чтобы при вставке на другой ПК не зацикливать передачу
                if self.global_clipboard:
                    self.global_clipboard["local_seq"] = get_clipboard_sequence_number()
                self.status_lbl.setText(
                    tr("📋 Скопировано с {0}: {1} — можно нажать Ctrl+V на этом ПК!").format(batch['src_host'], batch['names'])
                )

    def _broadcast_file_to_all(self):
        if not self.tiles:
            QMessageBox.information(self, tr("Нет подключенных ПК"), tr("Сначала подключите хотя бы один компьютер в сетку."))
            return
        files, _ = QFileDialog.getOpenFileNames(self, tr("Выберите файлы для рассылки на все подключенные ПК"))
        if not files:
            return
        for f in files:
            for tile in self.tiles.values():
                self.transfers.upload(f, tile.peer, {})
        self.status_lbl.setText(tr("Запущена рассылка {0} файл(ов) на {1} ПК").format(len(files), len(self.tiles)))

    def _on_transfer_progress(self, _tid: str, desc: str, sent: int, total: int):
        # Сюда попадают только передачи со старыми агентами 1.x
        self.status_lbl.setText(f"{desc} — {sent * 100 // max(1, total)}%")

    def _on_transfer_complete(self, _tid: str, msg: str):
        self.status_lbl.setText(tr("Готово: {0}").format(msg))

    def _on_transfer_finished(self, msg: str, ok: bool):
        self.status_lbl.setText(tr("Готово: {0}").format(msg) if ok else f"⚠ {msg}")
        if ok and self.fullscreen_tile is not None:
            self.fullscreen_tile.canvas.show_hint(tr("Готово: {0}").format(msg))

    def _refresh_transfers(self):
        state = self.transfers.snapshot()
        for w in (self.transfer_lbl, self.transfer_bar, self.transfer_cancel):
            w.setVisible(state is not None)
        if state:
            self.transfer_lbl.setText(state[0])
            self.transfer_bar.setValue(state[1])

    def _ask_password(self, peer, target: str, reason: str):
        """Окна с паролями показываем по одному, даже если пароль просят сразу четыре ПК."""
        self._password_queue.append((peer, target, reason))
        if self._password_open:
            return
        self._password_open = True
        try:
            while self._password_queue:
                peer, target, reason = self._password_queue.pop(0)
                if not peer.running:
                    continue
                # Пока ждали очереди, пароль могли ввести для всех ПК сразу
                if not reason and passwords.get(target):
                    peer.retry_login()
                    continue
                name = peer.hostname if target == peer.peer_id else (peer.bridge_hostname or target)
                dlg = passwords.PasswordDialog(name, reason, self)
                if dlg.exec() and dlg.edit.text():
                    remember = dlg.remember.isChecked()
                    passwords.put(target, dlg.edit.text(), remember)
                    if dlg.everywhere.isChecked():
                        passwords.put(passwords.ANY, dlg.edit.text(), remember)
                    peer.retry_login()
        finally:
            self._password_open = False

    def _on_peer_error(self, err: str):
        self.status_lbl.setText(f"⚠ {err}")
        if self.fullscreen_tile is not None:
            self.fullscreen_tile.canvas.show_hint(err, 5000)

    def changeEvent(self, event):
        if event.type() == QEvent.Type.ActivationChange:
            was_active = self._window_active
            self._window_active = self.isActiveWindow()
            try:
                self._main_hwnd = int(self.winId())
            except Exception:
                self._main_hwnd = 0
            self._sync_keyboard_hook_state()
            # При потере фокуса окном автоматически отпускаем все модификаторы на удаленном ПК,
            # чтобы Shift/Ctrl/Alt/Win никогда не залипали!
            if was_active and not self._window_active:
                tile = getattr(self, "active_tile", None)
                if tile and tile.peer and tile.peer.is_connected:
                    tile.peer.release_all_modifiers()
        super().changeEvent(event)

    def _sync_keyboard_hook_state(self):
        if not hasattr(self, "keyboard_hook") or not self.keyboard_hook:
            return
        should_hook = bool(self._window_active and self._main_hwnd and self._is_keyboard_capture_active())
        self.keyboard_hook.set_active(should_hook)

    def _on_app_focus_changed(self, _old, new):
        self._local_input_focused = isinstance(new, QLineEdit)
        self._sync_keyboard_hook_state()

    def _is_keyboard_capture_active(self) -> bool:
        """Проверяет (потокобезопасно), активен ли режим полного перехвата системных клавиш."""
        if not self._window_active or self._local_input_focused:
            return False
        tile = getattr(self, "active_tile", None)
        if not tile or not tile.peer or not tile.peer.is_connected:
            return False
        if not tile.input_enabled:
            return False
        return True

    def _on_hook_key_event(self, action: str, vk: int, scan: int, extended: bool):
        """Отправляет перехваченную системную клавишу (Win, Win+R, Alt+Tab) активному ПК."""
        tile = getattr(self, "active_tile", None)
        if tile and tile.peer and tile.peer.is_connected and tile.input_enabled:
            tile.canvas._key(action=action, vk=vk, scan=scan, extended=extended)

    def _on_hook_combo(self, combo: list[str]):
        """Отправляет перехваченную системную комбинацию (Ctrl+Shift+Esc, Ctrl+C и др.)."""
        tile = getattr(self, "active_tile", None)
        if tile and tile.peer and tile.peer.is_connected and tile.input_enabled:
            tile.canvas._key(combo=combo)

    def _on_smart_paste(self):
        """Умная вставка Ctrl+V (файлы/папки/текст с этого ПК или другого удаленного ПК)."""
        tile = getattr(self, "active_tile", None)
        if tile and tile.peer and tile.peer.is_connected and tile.input_enabled:
            tile.paste_global_clipboard_here()

    def _on_smart_copy(self):
        """После Ctrl+C на удаленном ПК забираем его буфер обмена с небольшой задержкой."""
        tile = getattr(self, "active_tile", None)
        if tile and tile.peer and tile.peer.is_connected and tile.input_enabled:
            QTimer.singleShot(150, tile.pull_remote_clipboard)

    def closeEvent(self, event):
        if hasattr(self, "keyboard_hook") and self.keyboard_hook:
            self.keyboard_hook.stop()
        for tile in list(self.tiles.values()):
            tile.peer.disconnect_from_peer()
        event.accept()


def main():
    from src.common.single_instance import acquire_single_instance

    mutex = acquire_single_instance(
        "Local\\QuaDeskControlCenter_SingleInstance",
        window_title_substring="QuaDesk Control Center",
    )
    if mutex is None:
        sys.exit(0)

    app = QApplication(sys.argv)
    app.setStyleSheet(DARK_STYLESHEET)
    win = QuaDeskControlWindow()
    win._single_instance_mutex = mutex
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
