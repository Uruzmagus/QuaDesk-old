from _env import *
PORT = 51100; T = setup(PORT)
import threading, time, socket, base64, json, struct, urllib.request, ctypes, shutil
from src.client import agent_server, web, desktop, ops
from src.common import transfer as tr
from src.common.config import save_agent_settings
from src.common.protocol import *
logs = []; srv = agent_server.QuaDeskAgentServer(port=PORT, log_callback=logs.append); assert srv.start()
R = {"ip": "127.0.0.1", "port": PORT}
def conn(): s = tr.open_agent_socket(R); s.settimeout(8); return s
def ex(cmd, shell="cmd", **k):
    s = conn(); s.settimeout(20); send_packet(s, dict({"type": "exec", "command": cmd, "shell": shell}, **k)); out = ""
    while True:
        p = recv_packet(s)
        if p is None: return out, None
        if p[0]["type"] == "exec_out": out += p[0]["text"]
        else: s.close(); return out, p[0]
# веб-пульт
w = web.WebRemote(srv, "127.0.0.1", PORT+2); check("веб-порт", w.start())
def http(host, extra=""):
    c = socket.create_connection(("127.0.0.1", PORT+2), 5); c.sendall(("GET /ws HTTP/1.1\r\nHost: %s\r\n%s\r\n" % (host, extra)).encode()); return c
H = "127.0.0.1:%d" % (PORT+2)
page = urllib.request.urlopen("http://"+H+"/").read().decode(); check("страница", "QuaDesk" in page and "{{HOST}}" not in page)
WS = "Upgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\nOrigin: http://%s\r\n"
check("чужой Host", b"403" in http("evil.com").recv(100)); check("чужой Origin", b"403" in http(H, WS % "evil.com").recv(100))
c = http(H, WS % H); hd = b""
while b"\r\n\r\n" not in hd: hd += c.recv(1)
check("рукопожатие", b"s3pPLMBiTxaQ9kYGzzhZRbK+xOo=" in hd)
def wsend(o): d = json.dumps(o).encode(); m = b"abcd"; c.sendall(struct.pack("!BB", 0x81, 0x80 | len(d)) + m + bytes(x ^ m[i & 3] for i, x in enumerate(d)))
wsend({"type": "exec", "command": "echo 1"}); wsend({"type": "start_stream", "fps": 10, "quality": 50, "max_width": 640})
h2 = recv_exact(c, 2); n = h2[1]; n = int.from_bytes(recv_exact(c, {126: 2, 127: 8}[n]), "big") if n > 125 else n; m = recv_exact(c, n); hl, pl = struct.unpack("!II", m[:8]); fr = json.loads(m[8:8+hl])
check("кадр в браузер, команды запрещены", fr["type"] == "frame" and m[8+hl:][:2] == b"\xff\xd8", fr["scaled_w"]); c.close(); w.stop()
# роли: служба + агент пользователя
srv.stop(); time.sleep(.3)
core = agent_server.QuaDeskAgentServer(port=PORT, role="core", log_callback=logs.append); user = agent_server.QuaDeskAgentServer(role="user", log_callback=logs.append)
check("служба стартует", core.start()); s = conn(); send_packet(s, {"type": "clipboard_get"}); p = recv_packet(s); check("без пользователя - понятная ошибка", p and "не вошёл" in p[0].get("message", ""), p); s.close()
check("агент пользователя", user.start()); s = conn(); send_packet(s, {"type": "list_dir", "path": str(T)}); check("папки через службу", recv_packet(s)[0]["type"] == "dir_listing"); s.close()
f = T/"f.bin"; f.write_bytes(os.urandom(9_000_000)); saved = tr.with_retries(R, lambda s: tr.send_path(s, f, {})); check("файл через службу", Path(saved).read_bytes() == f.read_bytes())
o, e = ex("echo через службу"); check("команда через службу", "через службу" in o)
s = conn(); send_packet(s, {"type": "start_stream", "fps": 30, "codecs": ["h264"], "max_width": 0}); p = recv_packet(s); check("видео через службу", p[0]["type"] == "frame"); s.close()
print("\n".join(logs[-6:])); core.stop(); user.stop(); shutil.rmtree(T, ignore_errors=True); done()
