# -*- coding: utf-8 -*-
"""
Виджет одного компьютера в сетке Центра Управления QuaDesk (DesktopTileWidget):
- Интерактивный экран рабочего стола
- Прямая передача мыши, прокрутки, текста и горячих клавиш
- Прямой Drag-and-Drop файлов:
    1) Прямо с видеокартинки рабочего стола (Alt + Перетаскивание мышью или режим "Захват с экрана")
       на экран другого ПК (в открытую под курсором папку Проводника или на Рабочий стол)
    2) Из встроенной панели файлов одного ПК на экран или панель файлов другого ПК
    3) Из локального Проводника Windows на экран или панель файлов любого ПК
"""

import json
import os
import time
from pathlib import Path
from typing import Callable, Optional

from PyQt6.QtCore import QMimeData, QPoint, QPointF, QRect, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QAction,
    QColor,
    QDrag,
    QFont,
    QImage,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QPixmap,
    QPolygonF,
    QWheelEvent,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from src.common.lang import tr
from src.common.config import get_desktop_path
from src.common.win_shell import (
    get_clipboard_files,
    get_clipboard_sequence_number,
    get_clipboard_text,
)
from src.control.peer_connection import PeerConnection

CURSORS = {
    "arrow": Qt.CursorShape.ArrowCursor, "ibeam": Qt.CursorShape.IBeamCursor, "wait": Qt.CursorShape.WaitCursor,
    "cross": Qt.CursorShape.CrossCursor, "nwse": Qt.CursorShape.SizeFDiagCursor,
    "nesw": Qt.CursorShape.SizeBDiagCursor, "ew": Qt.CursorShape.SizeHorCursor,
    "ns": Qt.CursorShape.SizeVerCursor, "move": Qt.CursorShape.SizeAllCursor,
    "no": Qt.CursorShape.ForbiddenCursor, "hand": Qt.CursorShape.PointingHandCursor,
    "progress": Qt.CursorShape.BusyCursor, "hidden": Qt.CursorShape.BlankCursor,
}
BUTTONS = {
    Qt.MouseButton.LeftButton: "left", Qt.MouseButton.RightButton: "right", Qt.MouseButton.MiddleButton: "middle",
    Qt.MouseButton.BackButton: "x1", Qt.MouseButton.ForwardButton: "x2",
}

MIME_QUADESK_REMOTE_FILE = "application/x-quadesk-remote-file"


def format_size(size_bytes: int) -> str:
    if size_bytes <= 0:
        return "—"
    for unit in (tr("Б"), tr("КБ"), tr("МБ"), tr("ГБ")):
        if size_bytes < 1024 or unit == tr("ГБ"):
            return f"{size_bytes:.0f} {unit}" if unit == tr("Б") else f"{size_bytes:.1f} {unit}"
        size_bytes /= 1024.0
    return tr("{0:.1f} ГБ").format(size_bytes)


def create_drag_badge_pixmap(title: str, subtitle: str) -> QPixmap:
    """Рисует красивый бейдж перетаскиваемого файла возле курсора при Drag-and-Drop."""
    w, h = 280, 56
    pix = QPixmap(w, h)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)

    p.setBrush(QColor(22, 27, 34, 240))
    p.setPen(QPen(QColor(56, 139, 253), 2))
    p.drawRoundedRect(2, 2, w - 4, h - 4, 10, 10)

    p.setPen(QColor(255, 255, 255))
    f1 = QFont("Segoe UI", 10, QFont.Weight.Bold)
    p.setFont(f1)
    display_title = title if len(title) <= 28 else title[:25] + "..."
    p.drawText(QRect(14, 7, w - 28, 22), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, f"📦 {display_title}")

    p.setPen(QColor(139, 148, 158))
    f2 = QFont("Segoe UI", 8)
    p.setFont(f2)
    p.drawText(QRect(14, 28, w - 28, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, subtitle)
    p.end()
    return pix


class RemoteScreenCanvas(QWidget):
    """
    Интерактивный холст отображения удаленного рабочего стола.
    Принимает сброс файлов (Drop) в конкретную точку экрана (X, Y)
    и позволяет захватывать файлы прямо с экрана (Alt + Drag или режим Grab).
    """

    file_dropped_on_screen = pyqtSignal(dict, int, int)  # payload_info, remote_x, remote_y
    local_files_dropped_on_screen = pyqtSignal(list, int, int)  # [paths], remote_x, remote_y
    focus_activated = pyqtSignal()

    def __init__(self, tile: "DesktopTileWidget"):
        super().__init__(tile)
        self.tile = tile
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMinimumSize(260, 160)

        self.current_image: Optional[QImage] = None
        self.remote_w = 1920
        self.remote_h = 1080
        self._draw_rect = QRect(0, 0, 1, 1)

        self._drag_hover = False
        self._hover_pos = QPoint(0, 0)
        self._grab_mode_once = False
        self._last_move_sent = 0.0
        self._pending_grab_req_id: Optional[str] = None

        # Курсор удалённого ПК рисуем сами, только когда мышь не над этим экраном
        self._remote_cursor = (-1, -1)
        self._draw_cursor = False
        self._mouse_inside = False
        self.message = tr("Подключение…")
        self.hint = ""
        self._held: dict[int, tuple[int, bool]] = {}  # зажатые на удалённом ПК клавиши

        # Из движений мыши отправляем только последнюю позицию, ~120 раз в секунду
        self._pending_move: Optional[tuple[int, int]] = None
        self._last_remote_pos: tuple[int, int] = (-1, -1)
        self._move_timer = QTimer(self)
        self._move_timer.setInterval(8)
        self._move_timer.timeout.connect(self._flush_mouse_move)
        self._move_timer.start()
        self._hint_timer = QTimer(self)
        self._hint_timer.setSingleShot(True)
        self._hint_timer.timeout.connect(self._clear_hint)

    def show_hint(self, text: str, msec: int = 3000):
        self.hint = text
        self._hint_timer.start(msec)
        self.update()

    def _clear_hint(self):
        self.hint = ""
        self.update()

    def set_message(self, text: str):
        self.message = text
        if text:
            self._held.clear()
        self.update()

    def _flush_mouse_move(self):
        if self._pending_move is None:
            return
        x, y = self._pending_move
        self._pending_move = None
        self._mouse("move", x, y)

    def _can_control(self) -> bool:
        return self.tile.peer.is_connected and self.tile.input_enabled

    def _mouse(self, action: str, x: int, y: int, **kw):
        """Отправляет мышь этому ПК, а в общем режиме - в ту же точку на всех открытых ПК."""
        self._last_remote_pos = (x, y)
        for peer in self.tile.targets():
            if peer is self.tile.peer:
                peer.send_mouse(action, x, y, **kw)
            else:
                peer.send_mouse(action, x * peer.remote_width // self.remote_w,
                                y * peer.remote_height // self.remote_h, **kw)

    def _key(self, **kw):
        for peer in self.tile.targets():
            peer.send_key(**kw)

    def set_remote_cursor(self, x: int, y: int, shape: str):
        self._remote_cursor = (x, y)
        self._draw_cursor = shape not in ("baked", "hidden")
        if shape != "baked":
            self.setCursor(CURSORS.get(shape, Qt.CursorShape.ArrowCursor))
        if not self._mouse_inside:
            self.update()

    def set_frame(self, img: QImage, orig_w: int, orig_h: int):
        self.current_image = img
        self.remote_w = max(1, orig_w)
        self.remote_h = max(1, orig_h)
        self.update()

    def widget_to_remote_coords(self, pos: QPoint) -> tuple[int, int]:
        """Переводит координаты внутри виджета в реальные координаты экрана удаленного ПК."""
        r = self._draw_rect
        if r.width() <= 1 or r.height() <= 1:
            return 0, 0
        rx = (pos.x() - r.left()) / float(r.width())
        ry = (pos.y() - r.top()) / float(r.height())
        rx = max(0.0, min(1.0, rx))
        ry = max(0.0, min(1.0, ry))
        return int(rx * self.remote_w), int(ry * self.remote_h)

    def paintEvent(self, event):
        painter = QPainter(self)
        w, h = self.width(), self.height()
        painter.fillRect(0, 0, w, h, QColor("#070A0E"))

        if self.current_image and not self.current_image.isNull():
            img_w = self.current_image.width()
            img_h = self.current_image.height()
            scale = min(w / float(img_w), h / float(img_h))
            draw_w = max(1, int(img_w * scale))
            draw_h = max(1, int(img_h * scale))
            x0 = (w - draw_w) // 2
            y0 = (h - draw_h) // 2
            self._draw_rect = QRect(x0, y0, draw_w, draw_h)
            # Пиксель в пиксель сглаживать нельзя: текст станет мутным
            ratio = self.devicePixelRatioF()
            exact = abs(draw_w * ratio - img_w) < 2 and abs(draw_h * ratio - img_h) < 2
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, not exact)
            painter.drawImage(self._draw_rect, self.current_image)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if self._draw_cursor and not self._mouse_inside and self._remote_cursor[0] >= 0:
                cx = x0 + self._remote_cursor[0] * draw_w / self.remote_w
                cy = y0 + self._remote_cursor[1] * draw_h / self.remote_h
                painter.setPen(QPen(QColor("#000000"), 1))
                painter.setBrush(QColor("#FFFFFF"))
                painter.drawPolygon(QPolygonF([QPointF(cx + a, cy + b) for a, b in (
                    (0, 0), (0, 14), (3, 11), (7, 17), (9, 16), (5, 10), (10, 10))]))
        else:
            self._draw_rect = QRect(0, 0, w, h)

        if self.message:
            painter.fillRect(self._draw_rect, QColor(7, 10, 14, 190))
            painter.setPen(QColor("#C9D1D9"))
            painter.setFont(QFont("Segoe UI", 11))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap, self.message)

        # Рамка активного экрана; в полноэкранном режиме не нужна
        if self.hasFocus() and not self.tile.fullscreen:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor("#F0883E" if self.tile.broadcasting() else "#388BFD"), 2))
            painter.drawRect(1, 1, w - 2, h - 2)

        if self.hint:
            pill = QRect((w - 420) // 2, 18, 420, 36)
            painter.setBrush(QColor(13, 17, 23, 225))
            painter.setPen(QPen(QColor("#30363D"), 1))
            painter.drawRoundedRect(pill, 9, 9)
            painter.setPen(QColor("#FFFFFF"))
            painter.setFont(QFont("Segoe UI", 10))
            painter.drawText(pill, Qt.AlignmentFlag.AlignCenter, self.hint)

        # Подсказка если включен режим захвата файла с экрана
        if self._grab_mode_once:
            banner = QRect(12, 12, min(w - 24, 460), 34)
            painter.setBrush(QColor(31, 111, 235, 230))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(banner, 8, 8)
            painter.setPen(QColor("#FFFFFF"))
            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            painter.drawText(
                banner,
                Qt.AlignmentFlag.AlignCenter,
                tr("🧲 Кликните по файлу/папке на экране этого ПК, чтобы перетащить на другой ПК"),
            )

        # Оверлей при наведении перетаскиваемого файла (Drag Over)
        if self._drag_hover:
            painter.setBrush(QColor(31, 111, 235, 55))
            painter.setPen(QPen(QColor("#58A6FF"), 3, Qt.PenStyle.DashLine))
            painter.drawRoundedRect(6, 6, w - 12, h - 12, 10, 10)

            rem_x, rem_y = self.widget_to_remote_coords(self._hover_pos)
            pill = QRect(max(10, (w - 380) // 2), max(10, h - 52), min(w - 20, 380), 38)
            painter.setBrush(QColor(13, 17, 23, 235))
            painter.setPen(QPen(QColor("#388BFD"), 1))
            painter.drawRoundedRect(pill, 8, 8)
            painter.setPen(QColor("#FFFFFF"))
            painter.setFont(QFont("Segoe UI", 9, QFont.Weight.Bold))
            painter.drawText(
                pill,
                Qt.AlignmentFlag.AlignCenter,
                tr("📥 Отпустите здесь → папка под курсором ({0}, {1}) или Рабочий стол").format(rem_x, rem_y),
            )

        painter.end()

    # --- События мыши и захвата файла с экрана ---
    def mousePressEvent(self, event: QMouseEvent):
        self.setFocus()
        self.focus_activated.emit()
        if not self.tile.peer.is_connected:
            return

        rem_x, rem_y = self.widget_to_remote_coords(event.position().toPoint())
        self._last_remote_pos = (rem_x, rem_y)

        # Если зажат Alt + Левый клик ИЛИ включена кнопка "Захват файла с экрана":
        # запрашиваем у агента файл под курсором (rem_x, rem_y) для кросс-ПК Drag-and-Drop!
        modifiers = event.modifiers()
        if (modifiers & Qt.KeyboardModifier.AltModifier) or self._grab_mode_once:
            self._grab_mode_once = False
            self.update()
            self.tile.peer.grab_file_at_screen_point(rem_x, rem_y)
            return

        if self.tile.input_enabled and event.button() in BUTTONS:
            self._pending_move = None
            self._mouse("down", rem_x, rem_y, button=BUTTONS[event.button()])

    # Второе нажатие двойного клика - обычное нажатие: удалённая Windows сама поймёт, что клик двойной
    mouseDoubleClickEvent = mousePressEvent

    def mouseReleaseEvent(self, event: QMouseEvent):
        if self._can_control() and event.button() in BUTTONS:
            self._pending_move = None
            self._mouse("up", *self.widget_to_remote_coords(event.position().toPoint()),
                        button=BUTTONS[event.button()])

    def mouseMoveEvent(self, event: QMouseEvent):
        if self._can_control():
            self._pending_move = self.widget_to_remote_coords(event.position().toPoint())

    def wheelEvent(self, event: QWheelEvent):
        if self._can_control():
            delta = event.angleDelta()
            pos = self.widget_to_remote_coords(event.position().toPoint())
            self._mouse("wheel", *pos, delta=delta.y(), hdelta=-delta.x())

    def enterEvent(self, event):
        super().enterEvent(event)
        self._mouse_inside = True
        if self.window() and self.window().isActiveWindow():
            from PyQt6.QtWidgets import QApplication
            fw = QApplication.focusWidget()
            if not isinstance(fw, QLineEdit):
                self.setFocus()
        self.focus_activated.emit()
        self.update()

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._mouse_inside = False
        self.update()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.focus_activated.emit()
        self.update()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self.release_keys()
        self.update()

    def release_keys(self):
        held, self._held = self._held, {}
        for vk, (scan, ext) in held.items():
            self._key(action="up", vk=vk, scan=scan, extended=ext)

    def focusNextPrevChild(self, _next: bool) -> bool:
        # Не позволяем клавише Tab уводить фокус с удаленного экрана на соседние кнопки!
        return False

    # --- События клавиатуры ---
    def keyPressEvent(self, event: QKeyEvent):
        if not self._can_control():
            return
        vk = int(event.nativeVirtualKey() or 0)
        mods = event.modifiers()
        ctrl = bool(mods & Qt.KeyboardModifier.ControlModifier)
        alt = bool(mods & Qt.KeyboardModifier.AltModifier)

        # Эти два сочетания обычно ловит системный хук; здесь запасной путь
        if ctrl and not alt and not mods & Qt.KeyboardModifier.ShiftModifier:
            if vk == 0x43:
                self._key(combo=["ctrl", "c"])
                QTimer.singleShot(150, self.tile.pull_remote_clipboard)
                return
            if vk == 0x56:
                self.tile.paste_global_clipboard_here()
                return

        # Обычный текст отправляем символами: раскладки двух ПК могут не совпадать.
        # Всё остальное - настоящими нажатиями, поэтому Ctrl+клик и удержание работают.
        text = event.text()
        altgr = ctrl and alt and text and text.isprintable()
        if text and text.isprintable() and vk != 0x20 and (altgr or not (ctrl or alt)):
            self._key(action="press", text=text)
            return
        if vk:
            scan = int(event.nativeScanCode())
            self._held[vk] = (scan & 0xFF, bool(scan & 0x100))
            self._key(action="down", vk=vk, scan=scan & 0xFF, extended=bool(scan & 0x100))

    def keyReleaseEvent(self, event: QKeyEvent):
        vk = int(event.nativeVirtualKey() or 0)
        if vk in self._held and not event.isAutoRepeat():
            scan, ext = self._held.pop(vk)
            self._key(action="up", vk=vk, scan=scan, extended=ext)
        event.accept()

    # --- Прием перетаскиваемых файлов (Drag-and-Drop прямо на экран!) ---
    def dragEnterEvent(self, event):
        md = event.mimeData()
        if md.hasFormat(MIME_QUADESK_REMOTE_FILE) or md.hasUrls():
            self._drag_hover = True
            self._hover_pos = event.position().toPoint()
            event.acceptProposedAction()
            self.update()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        self._hover_pos = event.position().toPoint()
        event.acceptProposedAction()
        self.update()

    def dragLeaveEvent(self, event):
        self._drag_hover = False
        self.update()

    def dropEvent(self, event):
        self._drag_hover = False
        pos = event.position().toPoint()
        rem_x, rem_y = self.widget_to_remote_coords(pos)
        md = event.mimeData()

        if md.hasFormat(MIME_QUADESK_REMOTE_FILE):
            try:
                raw = bytes(md.data(MIME_QUADESK_REMOTE_FILE)).decode("utf-8")
                info = json.loads(raw)
                self.file_dropped_on_screen.emit(info, rem_x, rem_y)
                event.acceptProposedAction()
            except Exception:
                pass
        elif md.hasUrls():
            local_paths = [u.toLocalFile() for u in md.urls() if u.isLocalFile() and os.path.exists(u.toLocalFile())]
            if local_paths:
                self.local_files_dropped_on_screen.emit(local_paths, rem_x, rem_y)
                event.acceptProposedAction()
        self.update()


class RemoteFileTreeWidget(QTreeWidget):
    """
    Дерево/таблица файлов удаленного ПК с поддержкой перетаскивания (Drag) наружу
    на другие рабочие столы и приема (Drop) файлов с других ПК или из Windows.
    """

    remote_file_dropped = pyqtSignal(dict)
    local_files_dropped = pyqtSignal(list)

    def __init__(self, tile: "DesktopTileWidget"):
        super().__init__(tile)
        self.tile = tile
        self.setColumnCount(3)
        self.setHeaderLabels([tr("Имя файла / папки"), tr("Размер"), tr("Тип")])
        self.setAlternatingRowColors(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragDrop)

        header = self.header()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)

    def startDrag(self, supportedActions):
        items = self.selectedItems()
        if not items:
            return
        file_list = []
        for it in items:
            path = it.data(0, Qt.ItemDataRole.UserRole)
            is_dir = bool(it.data(0, Qt.ItemDataRole.UserRole + 1))
            name = it.text(0)
            if path and name != tr(".. (Наверх)"):
                file_list.append({"path": path, "name": name, "is_dir": is_dir})
        if not file_list:
            return

        payload = {
            "source_ip": self.tile.peer.peer_id,
            "source_hostname": self.tile.peer.hostname,
            "items": file_list,
        }
        md = QMimeData()
        md.setData(MIME_QUADESK_REMOTE_FILE, json.dumps(payload, ensure_ascii=False).encode("utf-8"))

        drag = QDrag(self)
        drag.setMimeData(md)
        title = file_list[0]["name"] if len(file_list) == 1 else tr("{0} объектов").format(len(file_list))
        drag.setPixmap(create_drag_badge_pixmap(title, tr("Из {0}").format(self.tile.peer.hostname)))
        drag.exec(Qt.DropAction.CopyAction)

    def dragEnterEvent(self, event):
        md = event.mimeData()
        if md.hasFormat(MIME_QUADESK_REMOTE_FILE) or md.hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        event.acceptProposedAction()

    def dropEvent(self, event):
        md = event.mimeData()
        if md.hasFormat(MIME_QUADESK_REMOTE_FILE):
            try:
                raw = bytes(md.data(MIME_QUADESK_REMOTE_FILE)).decode("utf-8")
                info = json.loads(raw)
                self.remote_file_dropped.emit(info)
                event.acceptProposedAction()
            except Exception:
                pass
        elif md.hasUrls():
            local_paths = [u.toLocalFile() for u in md.urls() if u.isLocalFile() and os.path.exists(u.toLocalFile())]
            if local_paths:
                self.local_files_dropped.emit(local_paths)
                event.acceptProposedAction()


class DesktopTileWidget(QFrame):
    """
    Полноценная плитка одного удаленного ПК:
    - Верхняя панель управления
    - Живой интерактивный экран (RemoteScreenCanvas)
    - Встроенная панель проводника файлов (RemoteFileTreeWidget)
    """

    request_Cross_transfer = pyqtSignal(str, str, PeerConnection, dict)
    # (source_ip, remote_source_path, target_peer, dest)
    input_mode_changed = pyqtSignal()
    close_tile_signal = pyqtSignal(object)       # self
    global_clipboard_updated = pyqtSignal(dict)  # {"source_ip": ..., "files": [...], "text": ...}
    status_message_signal = pyqtSignal(str)

    fullscreen_requested = pyqtSignal(object)

    def __init__(self, peer: PeerConnection, transfers, get_global_clipboard_fn: Callable[[], dict],
                 broadcast_fn: Callable[[], Optional[list]], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.peer = peer
        self.transfers = transfers
        self.get_global_clipboard_fn = get_global_clipboard_fn
        self._broadcast_fn = broadcast_fn
        self.input_enabled = True
        self.fullscreen = False
        self._parent_dir = ""
        self.setStyleSheet(
            "DesktopTileWidget { background-color: #161B22; border: 1px solid #30363D; border-radius: 8px; }")
        self._build_ui()
        self._connect_signals()

    def targets(self) -> list:
        """ПК, которым уходит ввод: обычно один, в общем режиме - все открытые."""
        return self._broadcast_fn() or [self.peer]

    def broadcasting(self) -> bool:
        return self._broadcast_fn() is not None

    def _build_ui(self):
        self.root_layout = QVBoxLayout(self)
        self.root_layout.setContentsMargins(4, 3, 4, 4)
        self.root_layout.setSpacing(3)

        # Шапка: имя, нагрузка и три маленькие кнопки. Всё остальное - в меню «⋯»
        self.top_bar = QWidget()
        bar = QHBoxLayout(self.top_bar)
        bar.setContentsMargins(4, 0, 0, 0)
        bar.setSpacing(4)
        self.status_dot = QLabel("●")
        self.status_dot.setStyleSheet("color: #D29922; font-size: 11px;")
        self.title_lbl = QLabel(self.peer.hostname)
        self.title_lbl.setStyleSheet("font-weight: 700; font-size: 12px; color: #FFFFFF;")
        self.title_lbl.setToolTip(self._format_peer_title())
        self.stats_lbl = QLabel("")
        self.stats_lbl.setStyleSheet("color: #8B949E; font-size: 11px;")
        self.mon_combo = QComboBox()
        self.mon_combo.setStyleSheet("QComboBox { padding: 1px 6px; font-size: 11px; }")
        self.mon_combo.setVisible(False)
        self.mon_combo.currentIndexChanged.connect(self._on_monitor_changed)

        self.btn_menu = self._small_button("⋯", tr("Меню этого ПК"))
        self.btn_menu.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.btn_full = self._small_button("⛶", tr("На весь экран (F3)"))
        self.btn_full.clicked.connect(lambda: self.fullscreen_requested.emit(self))
        self.btn_close = self._small_button("✕", tr("Отключиться"))
        self.btn_close.clicked.connect(lambda: self.close_tile_signal.emit(self))
        self._build_menu()

        bar.addWidget(self.status_dot)
        bar.addWidget(self.title_lbl)
        bar.addSpacing(6)
        bar.addWidget(self.stats_lbl)
        bar.addStretch(1)
        for w in (self.mon_combo, self.btn_menu, self.btn_full, self.btn_close):
            bar.addWidget(w)
        self.root_layout.addWidget(self.top_bar)

        # 2. Вертикальный сплиттер: Сверху Живой Экран, Снизу Проводник Файлов этого ПК
        self.splitter = QSplitter(Qt.Orientation.Vertical)

        self.canvas = RemoteScreenCanvas(self)
        self.splitter.addWidget(self.canvas)

        # Нижняя панель файлов
        self.files_panel = QWidget()
        self.files_panel.setStyleSheet(
            "QPushButton, QLineEdit, QComboBox { padding: 2px 7px; font-size: 11px; font-weight: 400; }"
            "QTreeWidget { font-size: 11px; }")
        fp_layout = QVBoxLayout(self.files_panel)
        fp_layout.setContentsMargins(0, 2, 0, 0)
        fp_layout.setSpacing(3)

        nav_row = QHBoxLayout()
        nav_row.setSpacing(4)

        btn_up = QPushButton("⬆")
        btn_up.setFixedWidth(30)
        btn_up.setToolTip(tr("На уровень выше"))
        btn_up.clicked.connect(self._go_parent_dir)

        self.folder_Zero_combo = QComboBox()
        self.folder_Zero_combo.setMinimumWidth(120)
        self.folder_Zero_combo.setToolTip(tr("Быстрый переход к папкам этого ПК"))
        self.folder_Zero_combo.textActivated.connect(self._on_quick_folder_selected)

        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText(tr("Путь к папке на удаленном ПК..."))
        self.path_edit.returnPressed.connect(lambda: self.peer.request_dir(self.path_edit.text().strip()))

        btn_refresh = QPushButton("⟳")
        btn_refresh.setFixedWidth(30)
        btn_refresh.setToolTip(tr("Обновить список файлов"))
        btn_refresh.clicked.connect(lambda: self.peer.request_dir(self.path_edit.text().strip()))

        btn_send_local = QPushButton(tr("Отправить…"))
        btn_send_local.setToolTip(tr("Отправить файл со своего ПК в открытую папку"))
        btn_send_local.clicked.connect(self._choose_and_upload_local_file)

        btn_new_folder = QPushButton(tr("+ Папка"))
        btn_new_folder.setToolTip(tr("Создать новую папку в текущей директории на удалённом ПК"))
        btn_new_folder.clicked.connect(self._create_remote_folder)

        nav_row.addWidget(btn_up)
        nav_row.addWidget(self.folder_Zero_combo)
        nav_row.addWidget(self.path_edit, 1)
        nav_row.addWidget(btn_refresh)
        nav_row.addWidget(btn_send_local)
        nav_row.addWidget(btn_new_folder)
        fp_layout.addLayout(nav_row)

        self.file_tree = RemoteFileTreeWidget(self)
        self.file_tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        self.file_tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.file_tree.customContextMenuRequested.connect(self._show_file_context_menu)
        fp_layout.addWidget(self.file_tree, 1)

        self.splitter.addWidget(self.files_panel)
        self.splitter.setStretchFactor(0, 7)
        self.splitter.setStretchFactor(1, 3)
        self.splitter.setSizes([380, 160])

        self.root_layout.addWidget(self.splitter, 1)
        self.files_panel.setVisible(False)

    @staticmethod
    def _small_button(text: str, tip: str) -> QToolButton:
        btn = QToolButton()
        btn.setText(text)
        btn.setToolTip(tip)
        btn.setAccessibleName(tip)
        btn.setFixedSize(26, 22)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setStyleSheet(
            "QToolButton { background: transparent; color: #C9D1D9; border: none; border-radius: 5px; font-size: 13px; }"
            "QToolButton:hover { background: #30363D; } QToolButton::menu-indicator { image: none; }")
        return btn

    def _build_menu(self):
        menu = QMenu(self)

        def add(parent, text, slot, checkable=False, checked=False):
            act = QAction(text, self)
            act.setCheckable(checkable)
            if checkable:
                act.setChecked(checked)
                act.toggled.connect(slot)
            else:
                act.triggered.connect(lambda *_: slot())
            parent.addAction(act)
            return act

        self.act_files = add(menu, tr("Файлы"), self._on_toggle_files_panel, True)
        self.act_audio = add(menu, tr("Звук"), self.peer.set_audio, True)
        self.act_view_only = add(menu, tr("Только просмотр"), self._on_view_only, True)
        add(menu, tr("Пароль…"), lambda: self.peer.password_needed.emit(self.peer.peer_id, "change"))
        menu.addSeparator()
        keys = menu.addMenu(tr("Отправить клавиши"))
        for title, combo in (("Ctrl+Alt+Del", ["ctrl", "alt", "delete"]), (tr("Диспетчер задач"),
                             ["ctrl", "shift", "escape"]), ("Alt+Tab", ["alt", "tab"]), ("Win", ["win"]),
                             ("F3", ["f3"])):
            add(keys, title, lambda c=combo: self.peer.send_key(combo=c))
        keys.addSeparator()
        add(keys, tr("Отпустить залипшие клавиши"), self._release_remote_modifiers)
        add(menu, tr("Взять файл с экрана (Alt+клик)"), self._grab_from_screen)
        self.btn_menu.setMenu(menu)

    def _connect_signals(self):
        self.peer.connected_signal.connect(self._on_peer_connected)
        self.peer.state_signal.connect(self._on_state)
        self.peer.frame_ready.connect(self._on_frame_ready)
        self.peer.stats_signal.connect(self._on_stats)
        self.peer.cursor_signal.connect(self.canvas.set_remote_cursor)
        self.peer.dir_listing_signal.connect(self._on_dir_listing)
        self.peer.screen_file_grabbed_signal.connect(self._on_screen_file_grabbed)
        self.peer.clipboard_data_signal.connect(self._on_clipboard_data)

        # Drag-and-Drop на экран
        self.canvas.file_dropped_on_screen.connect(self._on_remote_file_dropped_on_screen)
        self.canvas.local_files_dropped_on_screen.connect(self._on_local_files_dropped_on_screen)

        # Drag-and-Drop в панель файлов
        self.file_tree.remote_file_dropped.connect(self._on_remote_file_dropped_in_tree)
        self.file_tree.local_files_dropped.connect(self._on_local_files_dropped_in_tree)

    def _format_peer_title(self) -> str:
        if self.peer.bridge_ip:
            bridge_name = self.peer.bridge_hostname or self.peer.bridge_ip
            return f"{self.peer.hostname} ({self.peer.ip} 🌉 {bridge_name})"
        return f"{self.peer.hostname} ({self.peer.ip})"

    def _on_peer_connected(self, info: dict):
        self.title_lbl.setText(self.peer.hostname)
        self.title_lbl.setToolTip(tr("{0}\nВерсия агента: {1}").format(self._format_peer_title(), info.get('version', '1.x')))
        self.act_audio.setEnabled(self.peer.supports("audio"))
        self._populate_special_folders(info.get("special_folders") or {})

    def _on_state(self, text: str):
        color = "#F85149" if text else "#3FB950"
        self.status_dot.setStyleSheet(f"color: {color}; font-size: 11px;")
        self.canvas.set_message(text)
        if text:
            self.stats_lbl.setText("")

    def _on_stats(self, st: dict):
        free = int(st.get("disk_free", 0)) / 2 ** 30
        self.stats_lbl.setText(tr("ЦП {0:.0f}%  ОЗУ {1:.0f}%  C: {2:.0f} ГБ").format(st.get('cpu', 0), st.get('mem', 0), free))
        self.stats_lbl.setToolTip(tr("{0} к/с, задержка {1} мс, {2}×{3}").format(self.peer.fps_shown, st.get('rtt', 0), self.peer.remote_width, self.peer.remote_height))
        low = free < 5 or st.get("mem", 0) > 95
        self.stats_lbl.setStyleSheet(f"color: {'#F0883E' if low else '#8B949E'}; font-size: 11px;")

    def _on_frame_ready(self):
        img = self.peer.take_frame()
        count = self.peer.monitors_count
        if count != max(1, self.mon_combo.count()):
            self.mon_combo.blockSignals(True)
            self.mon_combo.clear()
            for i in range(1, count + 1):
                self.mon_combo.addItem(tr("Экран {0}").format(i), i)
            self.mon_combo.setCurrentIndex(min(count, self.peer.current_monitor) - 1)
            self.mon_combo.setVisible(count > 1)
            self.mon_combo.blockSignals(False)
        if img is not None:
            self.canvas.set_frame(img, self.peer.remote_width, self.peer.remote_height)

    def set_fullscreen(self, on: bool):
        """Оставляет один экран удалённого ПК без рамок и кнопок."""
        self.fullscreen = on
        self.top_bar.setVisible(not on)
        self.files_panel.setVisible(not on and self.act_files.isChecked())
        self.root_layout.setContentsMargins(*((0, 0, 0, 0) if on else (4, 3, 4, 4)))
        self.root_layout.setSpacing(0 if on else 3)
        self.setStyleSheet("DesktopTileWidget { background-color: #000000; border: none; }" if on else
                           "DesktopTileWidget { background-color: #161B22; border: 1px solid #30363D; "
                           "border-radius: 8px; }")
        if on:
            self.canvas.setFocus()
            self.canvas.show_hint(tr("{0}   •   F3 — выйти из полного экрана").format(self.peer.hostname))

    def _on_monitor_changed(self, idx: int):
        mon_num = self.mon_combo.itemData(idx)
        if mon_num:
            self.peer.update_stream_settings(monitor_index=int(mon_num))

    def _on_view_only(self, checked: bool):
        self.canvas.release_keys()
        self.input_enabled = not checked
        self.input_mode_changed.emit()

    def _release_remote_modifiers(self):
        self.peer.release_all_modifiers()
        self.status_message_signal.emit(tr("Клавиши отпущены на {0}").format(self.peer.hostname))

    def _grab_from_screen(self):
        self.canvas._grab_mode_once = True
        self.canvas.update()

    def _on_toggle_files_panel(self, checked: bool):
        self.files_panel.setVisible(checked and not self.fullscreen)

    def _populate_special_folders(self, folders: dict[str, str]):
        if not folders:
            return
        self.folder_Zero_combo.blockSignals(True)
        self.folder_Zero_combo.clear()
        for label, fpath in folders.items():
            self.folder_Zero_combo.addItem(f"📌 {label}", fpath)
        self.folder_Zero_combo.blockSignals(False)

    def _on_quick_folder_selected(self, _text: str):
        fpath = self.folder_Zero_combo.currentData()
        if fpath:
            self.peer.request_dir(str(fpath))

    def _on_dir_listing(self, data: dict):
        cur_path = data.get("path", "")
        self._parent_dir = data.get("parent", cur_path)
        self.path_edit.setText(cur_path)

        if self.folder_Zero_combo.count() == 0 and data.get("special_folders"):
            self._populate_special_folders(data["special_folders"])

        self.file_tree.clear()
        if self._parent_dir and self._parent_dir != cur_path:
            up_item = QTreeWidgetItem([tr(".. (Наверх)"), "", tr("Папка")])
            up_item.setData(0, Qt.ItemDataRole.UserRole, self._parent_dir)
            up_item.setData(0, Qt.ItemDataRole.UserRole + 1, True)
            self.file_tree.addTopLevelItem(up_item)

        for entry in data.get("entries", []):
            is_dir = bool(entry.get("is_dir", False))
            icon_prefix = "📁 " if is_dir else "📄 "
            name_str = f"{icon_prefix}{entry.get('name', '')}"
            size_str = "—" if is_dir else format_size(int(entry.get("size", 0)))
            type_str = tr("Папка") if is_dir else tr("Файл")
            item = QTreeWidgetItem([name_str, size_str, type_str])
            item.setData(0, Qt.ItemDataRole.UserRole, entry.get("path", ""))
            item.setData(0, Qt.ItemDataRole.UserRole + 1, is_dir)
            item.setData(0, Qt.ItemDataRole.UserRole + 2, entry.get("name", ""))
            self.file_tree.addTopLevelItem(item)

    def _go_parent_dir(self):
        if self._parent_dir:
            self.peer.request_dir(self._parent_dir)

    def _on_item_double_clicked(self, item: QTreeWidgetItem, _col: int):
        path = item.data(0, Qt.ItemDataRole.UserRole)
        is_dir = bool(item.data(0, Qt.ItemDataRole.UserRole + 1))
        if not path:
            return
        if is_dir:
            self.peer.request_dir(path)
        else:
            # Двойной клик по файлу открывает его прямо на удаленном ПК!
            self.peer.open_item_on_remote(path)
            self.status_message_signal.emit(tr("Открыт файл на {0}: {1}").format(self.peer.hostname, Path(path).name))

    def _show_file_context_menu(self, pos: QPoint):
        item = self.file_tree.itemAt(pos)
        menu = QMenu(self)

        if item and item.text(0) != tr(".. (Наверх)"):
            path = item.data(0, Qt.ItemDataRole.UserRole)
            is_dir = bool(item.data(0, Qt.ItemDataRole.UserRole + 1))
            act_open = menu.addAction(tr("Открыть на этом ПК"))
            act_copy_cb = menu.addAction(tr("Копировать"))
            act_download = menu.addAction(tr("Скачать на мой Рабочий стол"))
            menu.addSeparator()
            act_del = menu.addAction(tr("Удалить"))

            chosen = menu.exec(self.file_tree.viewport().mapToGlobal(pos))
            if chosen == act_open:
                if is_dir:
                    self.peer.request_dir(path)
                else:
                    self.peer.open_item_on_remote(path)
            elif chosen == act_copy_cb:
                self.global_clipboard_updated.emit(
                    {
                        "source_ip": self.peer.peer_id,
                        "source_hostname": self.peer.hostname,
                        "files": [{"path": path, "name": Path(path).name, "is_dir": is_dir}],
                        "text": "",
                    }
                )
                self.status_message_signal.emit(
                    tr("Скопировано из {0}: {1}. Нажмите Ctrl+V или 'Вставить сюда' на любом ПК!").format(self.peer.hostname, Path(path).name)
                )
            elif chosen == act_download:
                self.transfers.download(self.peer, path, str(get_desktop_path()))
            elif chosen == act_del:
                answer = QMessageBox.question(
                    self, tr("Удалить?"), tr("Удалить безвозвратно с {0}?\n\n{1}").format(self.peer.hostname, path))
                if answer == QMessageBox.StandardButton.Yes:
                    self.peer.delete_item(path)

    def _choose_and_upload_local_file(self):
        files, _ = QFileDialog.getOpenFileNames(self, tr("Отправить файлы на {0}").format(self.peer.hostname))
        dest = self.path_edit.text().strip() or None
        for f in files:
            self.transfers.upload(f, self.peer, {"dest_dir": dest} if dest else {})

    def _create_remote_folder(self):
        name, ok = QInputDialog.getText(self, tr("Новая папка"), tr("Имя новой папки:"))
        if ok and name.strip():
            parent = self.path_edit.text().strip()
            self.peer.create_folder(parent, name.strip())

    # --- Обработка захвата файла прямо с экрана (Alt+Click или кнопка "Схватить с экрана") ---
    def _on_screen_file_grabbed(self, data: dict):
        items = data.get("items") or []
        if not items:
            self.status_message_signal.emit(
                tr("На экране {0} в этой точке не найдено выделенного файла. Выделите иконку на Рабочем столе или в Проводнике.").format(self.peer.hostname)
            )
            return

        # Сохраняем также в глобальный буфер обмена Центра Управления
        self.global_clipboard_updated.emit(
            {
                "source_ip": self.peer.peer_id,
                "source_hostname": self.peer.hostname,
                "files": items,
                "text": "",
            }
        )

        # Запускаем системный QDrag, чтобы пользователь сразу мог бросить захваченный с экрана файл на соседний рабочий стол!
        payload = {
            "source_ip": self.peer.peer_id,
            "source_hostname": self.peer.hostname,
            "items": items,
        }
        md = QMimeData()
        md.setData(MIME_QUADESK_REMOTE_FILE, json.dumps(payload, ensure_ascii=False).encode("utf-8"))

        drag = QDrag(self.canvas)
        drag.setMimeData(md)
        title = items[0]["name"] if len(items) == 1 else tr("{0} объектов").format(len(items))
        drag.setPixmap(create_drag_badge_pixmap(title, tr("С экрана {0} → перетащите на другой ПК").format(self.peer.hostname)))
        self.status_message_signal.emit(
            tr("Захвачен файл с экрана {0}: {1} — перетащите на любой другой рабочий стол!").format(self.peer.hostname, title)
        )
        drag.exec(Qt.DropAction.CopyAction)

    def drop_point(self, x: int, y: int) -> dict:
        """Точка на удалённом экране: файл попадёт в открытую под ней папку или на Рабочий стол."""
        if x < 0 or y < 0:
            return {"drop_x": -1, "drop_y": -1}
        return {"drop_x": x + self.peer.mon_left, "drop_y": y + self.peer.mon_top}

    # --- Обработка сброса файлов (Drop) на экран или в проводник этого ПК ---
    def _on_remote_file_dropped_on_screen(self, info: dict, rem_x: int, rem_y: int):
        source_ip = info.get("source_ip", "")
        for item in info.get("items", []):
            src_path = item.get("path", "")
            if src_path:
                self.request_Cross_transfer.emit(source_ip, src_path, self.peer, self.drop_point(rem_x, rem_y))

    def _on_local_files_dropped_on_screen(self, local_paths: list[str], rem_x: int, rem_y: int):
        for lp in local_paths:
            self.transfers.upload(lp, self.peer, self.drop_point(rem_x, rem_y))

    def _on_remote_file_dropped_in_tree(self, info: dict):
        source_ip = info.get("source_ip", "")
        dest_dir = self.path_edit.text().strip() or None
        for item in info.get("items", []):
            src_path = item.get("path", "")
            if src_path:
                self.request_Cross_transfer.emit(
                    source_ip, src_path, self.peer, {"dest_dir": dest_dir} if dest_dir else {})

    def _on_local_files_dropped_in_tree(self, local_paths: list[str]):
        dest_dir = self.path_edit.text().strip() or None
        for lp in local_paths:
            self.transfers.upload(lp, self.peer, {"dest_dir": dest_dir} if dest_dir else {})

    # --- Межкомпьютерный буфер обмена (Ctrl+C на ПК1 -> Ctrl+V на ПК2) ---
    def pull_remote_clipboard(self):
        self.peer.request_clipboard()

    def _on_clipboard_data(self, data: dict):
        files = data.get("files") or []
        text = data.get("text") or ""
        if files or text:
            self.global_clipboard_updated.emit(
                {
                    "source_ip": self.peer.peer_id,
                    "source_hostname": self.peer.hostname,
                    "files": files,
                    "text": text,
                }
            )
            if files:
                names = ", ".join(f["name"] for f in files[:2])
                self.status_message_signal.emit(tr("Буфер захвачен с {0}: {1}").format(self.peer.hostname, names))
            elif text:
                self.status_message_signal.emit(tr("Текст скопирован с {0} ({1} симв.)").format(self.peer.hostname, len(text)))

    def paste_global_clipboard_here(self):
        cb = self.get_global_clipboard_fn() or {}
        last_remote_seq = cb.get("local_seq", -1)
        cur_local_seq = get_clipboard_sequence_number()

        rem_x, rem_y = self.canvas._last_remote_pos

        # 1. Проверяем ЛОКАЛЬНЫЙ буфер обмена этого ПК (если пользователь скопировал файл/текст у себя)
        if cur_local_seq != last_remote_seq:
            local_files = get_clipboard_files()
            if local_files:
                names = ", ".join(Path(p).name for p in local_files[:2])
                if len(local_files) > 2:
                    names += f" (+{len(local_files) - 2})"
                self.status_message_signal.emit(
                    tr("📋 Вставка с этого ПК на {0}: {1}...").format(self.peer.hostname, names)
                )
                for lp in local_files:
                    self.transfers.upload(lp, self.peer, self.drop_point(rem_x, rem_y))
                return

            local_text = get_clipboard_text()
            if local_text:
                self.peer.send_clipboard_text(local_text)
                self.peer.send_key(combo=["ctrl", "v"])
                self.status_message_signal.emit(tr("📝 Текст с этого ПК вставлен на {0}").format(self.peer.hostname))
                return

        # 2. Иначе проверяем межкомпьютерный буфер (скопированный с другого удалённого ПК)
        source_ip = cb.get("source_ip", "")
        files = cb.get("files") or []
        text = cb.get("text") or ""

        if source_ip == self.peer.peer_id:
            # Скопировано на этом же удалённом ПК — выполняем нативный Ctrl+V
            self.peer.send_key(combo=["ctrl", "v"])
            return

        if files and source_ip:
            for f in files:
                src_path = f.get("path", "")
                if src_path:
                    self.request_Cross_transfer.emit(
                        source_ip, src_path, self.peer, self.drop_point(rem_x, rem_y)
                    )
        elif text:
            self.peer.send_clipboard_text(text)
            self.peer.send_key(combo=["ctrl", "v"])
            self.status_message_signal.emit(tr("📝 Текст вставлен на {0}").format(self.peer.hostname))
        else:
            self.peer.send_key(combo=["ctrl", "v"])
