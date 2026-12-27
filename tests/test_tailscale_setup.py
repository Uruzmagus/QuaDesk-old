"""Мастер Tailscale: шаги, настоящая загрузка и подпись, вход и окна на подставных данных. Систему не меняет.
Аргумент win7 проверяет окно на tkinter (Python 3.8), папка в TG_SHOTS сохраняет снимки окон."""
import os, sys, tempfile, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from _env import setup, check, done
setup(49990)
from src.common import tailscale_setup as ts
WIN7, SHOTS = "win7" in sys.argv, os.environ.get("TG_SHOTS")
SELF = {"TailscaleIPs": ["fd7a::1", "100.64.0.5"], "KeyExpiry": "2027-02-16T19:17:18Z"}
missing = dict(installed=False, backend="", connected=False, ip="", unattended=False, key_forever=False, key_until="")
fresh = ts.parse_state({"BackendState": "NeedsLogin", "Self": {}}, {})
half = ts.parse_state({"BackendState": "Running", "Self": SELF}, {})
full = ts.parse_state({"BackendState": "Running", "Self": {"TailscaleIPs": ["100.64.0.5"]}}, {"ForceDaemon": True})
off = ts.parse_state({"BackendState": "Stopped", "Self": SELF}, {"ForceDaemon": True})
dn = lambda st, m="client": [s["done"] for s in ts.steps(st, m)]
rd = lambda st, m="client": [s["ready"] for s in ts.steps(st, m)]
check("нет Tailscale", dn(missing) == [False] * 4 and rd(missing) == [True, False, False, False])
check("нужен вход", dn(fresh) == [True, False, False, False] and rd(fresh) == [True, True, False, False])
check("вошёл", dn(half) == [True, True, False, False] and half["key_until"] == "2027-02-16")
check("всё готово", all(dn(full)) and len(dn(full, "control")) == 3)
check("выключен", dn(off) == [True, False, False, False], off)
real = ts.read_state(); check("состояние этого ПК читается", real["backend"] != "" or not real["installed"], {k: v for k, v in real.items() if k != "ip"})

# вход: подставной tailscale, up отказывается, login печатает адрес
calls, urls, states = [], [], [dict(fresh, backend="NoState"), fresh]
class P:
    def __init__(self, a, **k): calls.append(a[1]); up = a[1] == "up"; self.stdout = [b"Error: changing settings\n"] if up else [b"To authenticate, visit:\n", b"\thttps://login.tailscale.com/a/xyz\n"]; self.code = int(up)
    def wait(self): return self.code
    def kill(self): pass
keep = ts.subprocess.Popen, ts.read_state, ts.time.sleep
class SP:  # только Popen подменён
    def __getattr__(self, n): return P if n == "Popen" else getattr(__import__("subprocess"), n)
real_sp, ts.subprocess, ts.read_state = ts.subprocess, SP(), lambda: states.pop(0)
ts.login(open_url=urls.append)
ts.subprocess, ts.read_state = real_sp, keep[1]
check("вход открывает страницу", calls == ["up", "login"] and urls == ["https://login.tailscale.com/a/xyz"], (calls, urls))

# настоящая загрузка (старый пакет, 19 МБ) и подпись; запуск msiexec подменён
runs, seen = [], []
ts.package_url = lambda u=ts.package_url(): (check("адрес пакета", u.startswith("https://pkgs.tailscale.com/stable/tailscale-setup-") and u.endswith(".msi"), u), ts.BASE_URL + "tailscale-setup-1.44.3-x86.msi")[1]
def fake_run(exe, params): runs.append((exe, params, os.path.getsize(params.split('"')[1]))); return 1223
ts.run_elevated = fake_run
try: ts.install(lambda p, t: seen.append((p, t))); err = ""
except RuntimeError as e: err = str(e)
check("скачано, подпись верна, отказ UAC понятен", len(runs) == 1 and runs[0][2] == 19735040 and "разрешение" in err, err)
check("ход загрузки", len(seen) > 20 and not os.path.exists(runs[0][1].split('"')[1] if runs else ""), len(seen))
bad = Path(tempfile.mkdtemp()) / "x.msi"; bad.write_bytes(b"MZ" * 999)
check("чужой файл отклонён", not ts.signed_by_tailscale(bad))

ts.read_state = lambda: cur
log = []; ts.run_step = lambda k, p: (log.append(k), p(40, "Скачиваю Tailscale: 68 из 163 МБ"), time.sleep(.6), (_ for _ in ()).throw(RuntimeError("Не удалось скачать Tailscale")) if k == "install" else None)
if WIN7:
    import tkinter as tk
    from src.common.tk_paths import fix_tk_paths; fix_tk_paths()
    from src.installer import setup_wizard_win7 as w
    from src.installer.network_page_tk import NetworkFrame
    w.installed_exe = lambda: ""
    app = w.SetupWizardWin7App(); root = app.root
    def pump(sec):
        t = time.time()
        while time.time() - t < sec: root.update(); time.sleep(.02)
    def shot(name):
        root.attributes("-topmost", True); pump(.3)
        if SHOTS:
            from PIL import ImageGrab
            x, y = root.winfo_rootx(), root.winfo_rooty(); ImageGrab.grab((x, y, x + root.winfo_width(), y + root.winfo_height())).save(Path(SHOTS) / (name + ".png"))
        check(name + ": всё влезло", root.winfo_height() >= root.winfo_reqheight(), (root.winfo_height(), root.winfo_reqheight()))
    pump(.3); shot("tk_wizard")
    cur = missing; app.network_state = missing; app.var_launch.set(False)
    app._on_finished(True, "ok", "")
    fr = [c for c in root.winfo_children() if isinstance(c, NetworkFrame)][0]
    pump(.3); check("установка началась сама", log == ["install"] and fr.busy == "install"); shot("tk_install")
    pump(1); check("ошибка видна", "Не удалось" in fr.status["text"] and fr.manual.winfo_manager()); shot("tk_error")
    cur = half; fr.refresh(); pump(.5); check("шаги обновились", not fr.rows["login"][3].winfo_manager() and fr.rows["unattended"][3]["state"] == "normal"); shot("tk_half")
    cur = full; fr.refresh(); pump(.5); check("готово", fr.close_btn["text"] == "Готово")
else:
    from PyQt6.QtWidgets import QApplication, QMessageBox
    from PyQt6.QtCore import QTimer
    from src.installer import setup_wizard as w
    app = QApplication([]); app.setStyleSheet(w.DARK_STYLESHEET); w.installed_exe = lambda: ""
    def pump(sec):
        t = time.time()
        while time.time() - t < sec: app.processEvents(); time.sleep(.01)
    def shot(win, name):
        pump(.1)
        if SHOTS: win.grab().save(str(Path(SHOTS) / (name + ".png")))
    win = w.SetupWizardWindow(); win.show(); shot(win, "qt_wizard")
    check("галочка Tailscale видна", win.chk_tailscale.isVisible())
    cur = missing; d = w.NetworkDialog("client", missing, auto_install=True); d.show(); pump(.3)
    check("установка началась сама", log == ["install"] and d.busy == "install" and d.bar.isVisible()); shot(d, "qt_install")
    pump(.8); check("ошибка видна", "скачать вручную" in d.status.text()); shot(d, "qt_error")
    cur = half; d.refresh(); pump(.4); check("шаги обновились", d.rows["login"][3].isHidden() and d.rows["unattended"][3].isEnabled()); shot(d, "qt_half")
    cur = full; d.refresh(); pump(.4); check("готово", d.close_btn.text() == "Готово"); d.close()
    shown = []; w.NetworkDialog = lambda *a, **k: type("D", (), {"exec": lambda s: shown.append(k)})()
    win.network_state = full; r1 = win._show_network(); win.network_state = half; r2 = win._show_network()
    check("настроенный ПК не беспокоим", not r1 and r2 and len(shown) == 1)
done()
