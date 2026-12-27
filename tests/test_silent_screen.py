"""Монитор спит: DXGI молчит, но картинка должна прийти."""
from _env import *
PORT = 51810; T = setup(PORT)
import socket, time
from src.client import agent_server, capture
from src.common.protocol import send_packet, recv_packet
class Silent:
    name = "TEST"
    def __init__(s, mon): pass
    def grab(s, t): time.sleep(t); return None
    def close(s): pass
capture._DxgiGrabber = Silent; capture.HAVE_DXGI = True
agent_server.QuaDeskAgentServer(port=PORT).start()
for codecs in (["h264"], []):
    s = socket.create_connection(("127.0.0.1", PORT), 5); s.settimeout(6); t = time.time()
    send_packet(s, {"type": "start_stream", "fps": 30, "quality": 70, "max_width": 1280, "codecs": codecs}); h = {}
    while h.get("type") != "frame":
        p = recv_packet(s)
        if p is None: break
        h = p[0]
    check("первый кадр %s" % (codecs or "jpeg"), h.get("type") == "frame" and h.get("key"), "%.1f с" % (time.time() - t)); s.close()
done()
