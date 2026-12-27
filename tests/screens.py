"""Снимки окон для README с выдуманными компьютерами:  python tests/screens.py папка [ru|en]"""
import os, shutil, subprocess, sys, time
from pathlib import Path
DEMO = r"C:\Users\Public\QuaDeskDemo"  # выдуманная папка: на снимках не должно быть настоящих файлов
if sys.argv[1] == "agent":  # отдельный процесс на каждый выдуманный компьютер
    _, _, ip, name, scene, lang = sys.argv
    os.environ["QUADESK_LANG"] = lang
    from _env import *
    setup(51910)
    import numpy as np, socket
    from PIL import Image, ImageDraw, ImageFont
    from src.client import agent_server, capture
    F = lambda s, b="": ImageFont.truetype(r"C:\Windows\Fonts\segoeui%s.ttf" % b, s); W, H = 1920, 1080
    M = ImageFont.truetype(r"C:\Windows\Fonts\consola.ttf", 24)
    top, bottom = [((24, 72, 140), (12, 28, 66)), ((20, 90, 90), (8, 30, 44)), ((92, 52, 120), (30, 18, 60)), ((120, 74, 34), (44, 24, 22))][int(scene)]
    g = np.linspace(0, 1, H)[:, None, None]; img = Image.fromarray((np.array(top) * (1 - g) + np.array(bottom) * g).repeat(W, 1).astype(np.uint8)); d = ImageDraw.Draw(img)
    for i, t in enumerate((("Reports", "Clients", "Backup") if lang == "en" else ("Отчёты", "Клиенты", "Архив"))):
        d.rounded_rectangle((48, 50 + i * 150, 128, 116 + i * 150), 8, (242, 196, 84)); d.text((88, 140 + i * 150), t, "white", F(22), "mm")
    d.rectangle((0, H - 56, W, H), (18, 22, 30)); d.text((W - 24, H - 28), "10:24", "white", F(24), "rm")
    for i in range(6): d.rounded_rectangle((W // 2 - 180 + i * 62, H - 46, W // 2 - 144 + i * 62, H - 10), 7, [(66, 133, 244), (52, 168, 83), (251, 188, 5), (234, 67, 53), (120, 120, 220), (90, 170, 200)][i])
    def window(x, y, w, h, title, dark=False):
        d.rounded_rectangle((x, y, x + w, y + h), 12, (22, 26, 34) if dark else (250, 251, 253)); d.rounded_rectangle((x, y, x + w, y + 46), 12, (40, 46, 58) if dark else (225, 230, 238))
        d.text((x + 20, y + 23), title, "white" if dark else (30, 34, 42), F(24), "lm"); d.text((x + w - 24, y + 23), "–   □   ✕", "white" if dark else (60, 64, 72), F(24) if 0 else ImageFont.truetype(r"C:\Windows\Fonts\seguisym.ttf", 22), "rm")
    en = lang == "en"
    if scene == "0":
        window(240, 90, 1500, 860, "Sales 2026" if en else "Продажи 2026"); rows = [("Item", "Qty", "Price", "Total")] if en else [("Товар", "Кол-во", "Цена", "Сумма")]
        rows += [(n, str(q), str(p), str(q * p)) for n, q, p in zip(("Monitor", "Keyboard", "Router", "Cable", "Printer", "Webcam", "Headset", "Dock") if en else ("Монитор", "Клавиатура", "Роутер", "Кабель", "Принтер", "Камера", "Гарнитура", "Док-станция"), (12, 40, 9, 150, 6, 18, 25, 7), (210, 35, 80, 4, 190, 45, 60, 130))]
        for i, r in enumerate(rows):
            if i % 2 == 0: d.rectangle((260, 156 + i * 84, 1720, 240 + i * 84), (232, 238, 248) if i else (200, 215, 240))
            for x, t in zip((290, 900, 1190, 1480), r): d.text((x, 198 + i * 84), t, (30, 34, 42), F(32, "" if i else "b"), "lm")
    elif scene == "1":
        window(240, 110, 1440, 820, "SERVER — PowerShell", True)
        for i, t in enumerate(("PS C:\\> Get-Service | Where Status -eq Running", "", "Status   Name               DisplayName", "------   ----               -----------", "Running  DNS                DNS Server", "Running  LanmanServer       Server", "Running  MSSQLSERVER        SQL Server", "Running  QuaDesk            QuaDesk", "Running  Spooler            Print Spooler", "Running  W32Time            Windows Time", "", "PS C:\\> Get-PSDrive C | Select Used,Free", "", "        Used         Free", "        ----         ----", "182340612096  329512046592", "", "PS C:\\> _")):
            d.text((270, 180 + i * 40), t, (120, 220, 150) if t.startswith("PS") else (214, 222, 232), M)
    elif scene == "2":
        window(200, 100, 1540, 850, "Checkout" if en else "Касса")
        for i in range(12):
            x, y = 230 + i % 4 * 250, 180 + i // 4 * 240; d.rounded_rectangle((x, y, x + 226, y + 210), 14, [(255, 224, 178), (200, 230, 201), (187, 222, 251)][i % 3])
            d.text((x + 113, y + 90), (("Coffee", "Tea", "Bun", "Juice", "Salad", "Soup", "Pie", "Water", "Cake", "Milk", "Pizza", "Fruit") if en else ("Кофе", "Чай", "Булка", "Сок", "Салат", "Суп", "Пирог", "Вода", "Торт", "Молоко", "Пицца", "Фрукты"))[i], (30, 34, 42), F(32, "b"), "mm"); d.text((x + 113, y + 150), str(2 + i % 5) + ".50", (70, 74, 82), F(28), "mm")
        d.rounded_rectangle((1260, 180, 1710, 760), 14, (236, 240, 246)); d.rounded_rectangle((1260, 790, 1710, 910), 14, (46, 160, 67)); d.text((1485, 850), "PAY 18.50" if en else "ОПЛАТА 18.50", "white", F(40, "b"), "mm")
        for i, t in enumerate(("2 × Coffee", "1 × Pie", "1 × Juice", "3 × Water") if en else ("2 × Кофе", "1 × Пирог", "1 × Сок", "3 × Вода")): d.text((1290, 230 + i * 70), t, (30, 34, 42), F(32), "lm")
    else:
        window(240, 110, 1440, 820, "Traffic" if en else "Трафик", True); r = np.random.default_rng(4); v = np.convolve(r.random(80), np.ones(7) / 7, "valid")
        for k in range(6): d.line((300, 250 + k * 110, 1620, 250 + k * 110), (50, 58, 72), 2)
        for off, c in ((0, (88, 166, 255)), (3, (63, 185, 80))): d.line([(300 + i * 18.8, 850 - (v[(i + off * 9) % len(v)] - .2) * 800) for i in range(71)], c, 5)
    img = np.dstack([np.asarray(img)[:, :, ::-1], np.full((H, W), 255, np.uint8)]).copy()
    class Fake:
        name = "TEST"
        def __init__(s, mon): s.n = 0
        def grab(s, t): s.n += 1; time.sleep(.1); img[0, 0, 0] = s.n % 255; return img, W, H
        def close(s): pass
    capture._DxgiGrabber = Fake; agent_server.get_local_tailscale_info = lambda: (name, ip)
    agent_server.ops.local_macs = lambda: []
    agent_server.get_desktop_path = lambda: Path(DEMO)
    agent_server.get_special_folders = lambda: {("Desktop" if en else "Рабочий стол"): DEMO, "C:": "C:\\"}
    srv = agent_server.QuaDeskAgentServer(port=51910)
    srv.stats = lambda: {"cpu": 7 + int(scene) * 9, "mem": 38 + int(scene) * 6, "disk_free": (214 - 40 * int(scene)) * 2 ** 30, "disk_total": 476 * 2 ** 30}
    real = socket.socket.bind; agent_server.socket.socket = type("S", (socket.socket,), {"bind": lambda s, a: real(s, (ip, a[1]) if a[1] == 51910 else a)})
    print(srv.start(), flush=True); time.sleep(100); os._exit(0)

OUT = Path(sys.argv[1]).resolve(); LANG = sys.argv[2] if len(sys.argv) > 2 else "en"; OUT.mkdir(exist_ok=True)
os.environ["QUADESK_LANG"] = LANG; os.environ["QT_QPA_PLATFORM"] = "offscreen"; os.environ["QT_QPA_FONTDIR"] = r"C:\Windows\Fonts"
from _env import *
T = setup(51910, "demo password")
NAMES = ["OFFICE-01", "SERVER", "CHECKOUT", "LAPTOP"]; IPS = ["127.0.10.%d" % i for i in (11, 12, 13, 14)]
if Path(DEMO).exists(): sys.exit(DEMO + " уже есть")
for n, size in (("Reports", 0), ("Clients", 0), ("Backup", 0), ("Price list.xlsx", 48), ("Invoice 1042.pdf", 212), ("Network map.png", 940)):
    p = Path(DEMO) / n; p.mkdir(parents=True) if not size else p.write_bytes(bytes(size * 1024))
agents = [subprocess.Popen([sys.executable, "-B", __file__, "agent", ip, n, str(i), LANG]) for i, (ip, n) in enumerate(zip(IPS, NAMES))]
try:
    from PyQt6.QtCore import QSettings; from PyQt6.QtWidgets import QApplication; from PyQt6.QtTest import QTest; from PyQt6.QtCore import Qt
    from src.common import tailscale; from src.common.config import DARK_STYLESHEET
    from src.control import control_app as ca, passwords; N = tailscale.TailscaleNode
    app = QApplication([]); app.setStyleSheet(DARK_STYLESHEET); app.setStyle("Fusion")
    def spin(t):
        e = time.time() + t
        while time.time() < e: app.processEvents(); time.sleep(.004)
    ca.discover_tailscale_nodes = lambda **k: [N(n, ip, "windows", True, agent_online=True) for n, ip in zip(NAMES, IPS)] + [
        N("WAREHOUSE", "192.168.1.50", "windows", True, agent_online=True, bridge_ip=IPS[1], bridge_hostname="SERVER"), N("RECEPTION", "127.0.10.20", "windows", False)]
    ca.QSettings = lambda *a: QSettings(str(T / "s.ini"), QSettings.Format.IniFormat)
    w = ca.QuaDeskControlWindow(); w.resize(1480, 860); w.show(); spin(3)
    spin(5); w.grab().save(str(OUT / ("grid-%s.png" % LANG)))
    a = list(w.tiles.values())[0]; w._set_active_tile(a); a.act_files.setChecked(True); spin(1); w.grab().save(str(OUT / ("files-%s.png" % LANG))); a.act_files.setChecked(False)
    m = w.btn_main_menu.menu(); m.popup(w.pos()); spin(.2); m.grab().save(str(OUT / ("menu-%s.png" % LANG))); m.close()
    m = a.btn_menu.menu(); m.popup(w.pos()); spin(.2); m.grab().save(str(OUT / ("menu2-%s.png" % LANG))); m.close()
    p = passwords.PasswordDialog("SERVER", "wrong", w); p.show(); spin(.3); p.grab().save(str(OUT / ("password-%s.png" % LANG))); p.close()
    d = ca.fleet.CommandDialog(w._online_nodes()[:4]); [c.setChecked(True) for c in d.checks]; d.edit.setText("ver"); d.show(); d._run(); spin(2.5); d.grab().save(str(OUT / ("command-%s.png" % LANG))); d.close()
    w.close()
    from src.client import client_app; client_app.get_local_tailscale_info = lambda: ("OFFICE-01", "100.101.102.103")
    from src.client import agent_server; agent_server.get_local_tailscale_info = client_app.get_local_tailscale_info; from src.common import auth; auth.is_configured = lambda: False
    agent_server.QuaDeskAgentServer.start = lambda s: s.log("Agent 1.0.0 started: 100.101.102.103:49880 (OFFICE-01)" if LANG == "en" else "Агент 1.0.0 запущен: 100.101.102.103:49880 (OFFICE-01)") or True
    agent_server.QuaDeskAgentServer.incoming_dir = r"C:\Users\User\Desktop"
    c = client_app.QuaDeskClientWindow(); c.show(); spin(2.5); c.grab().save(str(OUT / ("agent-%s.png" % LANG)))
    q = client_app.PasswordWindow(); q.show(); spin(.3); q.grab().save(str(OUT / ("newpass-%s.png" % LANG))); q.close()
    from src.installer import setup_wizard as sw, network_page as np_
    for mode, title in (("client", "QuaDesk Client Agent"), ("control", "QuaDesk Control Center")):
        sw.load_installer_meta = lambda: {"mode": mode, "title": title, "exe_name": "x.exe", "folder_name": title, "shortcut_name": title, "default_autorun": mode == "client"}
        s = sw.SetupWizardWindow(); s.show(); spin(1); s.grab().save(str(OUT / ("setup-%s-%s.png" % (mode, LANG)))); s.hide()
    n = np_.NetworkDialog("client", {"installed": True, "backend": "NeedsLogin", "connected": False, "ip": "", "unattended": False, "key_forever": False, "key_until": ""}); n.show(); spin(.5); n.grab().save(str(OUT / ("network-%s.png" % LANG)))
    print("снимки:", *(f.name for f in sorted(OUT.glob("*-%s.png" % LANG))), flush=True)
finally:
    for a in agents: a.kill()
    shutil.rmtree(DEMO, ignore_errors=True)
os._exit(0)
