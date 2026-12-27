from _env import *
PORT = 51610; T = setup(PORT); os.environ["QT_QPA_PLATFORM"] = "offscreen"
import time, threading, numpy as np
from src.client import agent_server, capture
img = np.random.default_rng(1).integers(0, 255, (68, 120, 1), np.uint8).repeat(16, 0).repeat(16, 1).repeat(4, 2)[:1080, :1920].copy()
class Fake:
    name = "TEST"
    def __init__(s, mon): s.n = 0
    def grab(s, t): s.n += 1; return np.roll(img, s.n*6, 0), 1920, 1080
    def close(s): pass
capture._DxgiGrabber = Fake
srv = agent_server.QuaDeskAgentServer(port=PORT); srv.start()
from PyQt6.QtWidgets import QApplication; app = QApplication([])
from src.control.peer_connection import PeerConnection; from src.control.desktop_tile import DesktopTileWidget
p = PeerConnection("t", "127.0.0.1", PORT); t = DesktopTileWidget(p, None, dict, lambda: None); t.resize(1930, 1120); t.show(); paints = [0]; o = t.canvas.paintEvent
rtt = []; p.stats_signal.connect(lambda s: rtt.append(s["rtt"]))
def pe(e): paints[0] += 1; o(e)
t.canvas.paintEvent = pe; p.connect_to_peer(60, 80, 0)
def spin(s):
    e = time.time()+s
    while time.time() < e: app.processEvents(); time.sleep(.001)
spin(3); paints[0] = 0; spin(6); fps = paints[0]/6; check("1920x1080, весь экран движется", fps > 45, "%.0f к/с нарисовано, кадр → подтверждение %s мс" % (fps, rtt[-1])); done()
