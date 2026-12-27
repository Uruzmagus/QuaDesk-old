from _env import *
PORT = 51210; T = setup(PORT); OUT = Path(sys.argv[1]) if sys.argv[1:] else T
os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["QT_QPA_FONTDIR"] = r"C:\Windows\Fonts"
import time, shutil
from PyQt6.QtCore import Qt, QPoint, QSettings; from PyQt6.QtWidgets import QApplication; from PyQt6.QtTest import QTest; from PyQt6.QtGui import QKeyEvent
from src.client.agent_server import QuaDeskAgentServer
from src.common.config import DARK_STYLESHEET; from src.common import tailscale
srv = QuaDeskAgentServer(port=PORT); assert srv.start()
from src.control import control_app as ca, desktop_tile as dt
N = tailscale.TailscaleNode
ca.discover_tailscale_nodes = lambda **k: [N("Домашний", "127.0.0.1", "windows", True, True, agent_online=True), N("Ноутбук", "127.0.0.2", "windows", True, agent_online=True), N("Работа", "192.168.0.50", "windows", False, bridge_ip="100.1.1.1", bridge_hostname="PC3"), N("Касса", "100.1.1.2", "windows", True)]
QSettings.setDefaultFormat(QSettings.Format.IniFormat); QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(T))
ca.QSettings = lambda *a: QSettings(str(T/"s.ini"), QSettings.Format.IniFormat)
app = QApplication([]); app.setStyleSheet(DARK_STYLESHEET); w = ca.QuaDeskControlWindow(); w.resize(1480, 860); w.show()
def spin(t):
    e = time.time()+t
    while time.time() < e: app.processEvents(); time.sleep(.004)
spin(3); w.add_or_focus_peer("Домашний", "127.0.0.1"); spin(2.5)
check("автоподключение + второй ПК", len(w.tiles) == 2 and all(t.peer.is_connected for t in w.tiles.values()))
tiles = list(w.tiles.values()); a = tiles[0]; w._set_active_tile(a)
check("картинка есть", all(t.canvas.current_image for t in tiles)); check("нагрузка ПК", "ЦП" in a.stats_lbl.text(), a.stats_lbl.text())
w.grab().save(str(OUT/"grid.png"))
sent = []; orig = type(a.peer).send
for t in tiles: t.peer.send = lambda h, p=b"", pp=t.peer: (sent.append((pp.ip, h)) if h["type"] in ("mouse", "key") else orig(pp, h, p)) or True
a.act_files.setChecked(True); spin(.4); a.canvas.setFocus(); c = QPoint(200, 150)
ms = lambda: [(h["action"]) for ip, h in sent if h["type"] == "mouse" and h["action"] != "move"]
QTest.mousePress(a.canvas, Qt.MouseButton.LeftButton, pos=c); QTest.mouseRelease(a.canvas, Qt.MouseButton.LeftButton, pos=c); QTest.mouseDClick(a.canvas, Qt.MouseButton.LeftButton, pos=c); 
check("двойной клик = ровно два нажатия", ms().count("down") - 1 == 2 or ms().count("down") == 2, ms())
w.grab().save(str(OUT/"files.png")); a.act_files.setChecked(False)
def key(kind, k, vk, text="", mods=Qt.KeyboardModifier.NoModifier, scan=30): app.sendEvent(a.canvas, QKeyEvent(kind, k, mods, scan, vk, 0, text))
P, Rl = QKeyEvent.Type.KeyPress, QKeyEvent.Type.KeyRelease; sent.clear()
key(P, Qt.Key.Key_Control, 0x11, mods=Qt.KeyboardModifier.ControlModifier); QTest.mousePress(a.canvas, Qt.MouseButton.LeftButton, pos=c); QTest.mouseRelease(a.canvas, Qt.MouseButton.LeftButton, pos=c); key(Rl, Qt.Key.Key_Control, 0x11)
seq = [(h.get("vk"), h["action"]) for _, h in sent if h["action"] != "move"]; check("Ctrl+клик", seq == [(17, "down"), (None, "down"), (None, "up"), (17, "up")], seq); sent.clear()
key(P, Qt.Key.Key_A, 0x41, "ф"); key(P, Qt.Key.Key_Z, 0x5A, "\x1a", Qt.KeyboardModifier.ControlModifier); check("русская буква и Ctrl+Z", sent[0][1].get("text") == "ф" and sent[1][1].get("vk") == 0x5A); a.canvas.release_keys(); sent.clear()
w.act_broadcast.setChecked(True); a.canvas._key(action="press", text="x"); check("ввод на все ПК", {ip for ip, _ in sent} == {"127.0.0.1", "127.0.0.2"}); w.act_broadcast.setChecked(False)
QTest.keyClick(a.canvas, Qt.Key.Key_F3); spin(1.2)
check("F3 - полный экран", w.fullscreen_tile is a and w.isFullScreen() and not w.sidebar.isVisible() and not a.top_bar.isVisible() and a.canvas.size() == w.size(), (a.canvas.size(), w.size()))
check("F3 не ушла на удалённый ПК", not any(h.get("vk") == 0x72 for _, h in sent)); w.grab().save(str(OUT/"full.png"))
srv.stop(); spin(1.5); check("обрыв виден", "потеряна" in a.canvas.message, a.canvas.message); w.grab().save(str(OUT/"lost.png"))
srv2 = QuaDeskAgentServer(port=PORT); srv2.start(); spin(5); check("сам переподключился", a.peer.is_connected and not a.canvas.message)
QTest.keyClick(a.canvas, Qt.Key.Key_F3); spin(.6); check("F3 - обратно", w.fullscreen_tile is None and not w.isFullScreen() and w.sidebar.isVisible() and tiles[1].isVisible())
w._close_tile(tiles[1]); spin(.3); m = w.btn_main_menu.menu(); m.popup(QPoint(20, 40)); spin(.2); m.grab().save(str(OUT/"menu.png")); m.close(); m = a.btn_menu.menu(); m.popup(QPoint(20, 40)); spin(.2); m.grab().save(str(OUT/"menu2.png")); m.close()
d = ca.fleet.CommandDialog(w._online_nodes()); d.checks[0].setChecked(True); d.edit.setText("echo проверка"); d.show(); d._run(); spin(3); check("команда на два ПК", all("проверка" in v.toPlainText() for v in d.views.values()) and len(d.views) == 2); d.grab().save(str(OUT/"cmd.png")); d.close()
w.close(); srv2.stop(); shutil.rmtree(T, ignore_errors=True); done()
