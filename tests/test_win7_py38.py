from _env import *
PORT = 51410; T = setup(PORT)
import time
from src.client import agent_server, video, audio, capture, client_app_win7, main_win7
from src.common import transfer as tr
from src.common.protocol import *
print(sys.version)
srv = agent_server.QuaDeskAgentServer(port=PORT); assert srv.start(); R = {"ip": "127.0.0.1", "port": PORT}
s = tr.open_agent_socket(R); send_packet(s, {"type": "ping"}); h = recv_packet(s)[0]; check("ping", h["flavor"] == "win7" and "h264" not in h["features"], h["features"])
send_packet(s, {"type": "start_stream", "fps": 25, "quality": 70, "max_width": 1920, "codecs": ["h264"], "client_cursor": True, "stats": True}); n = 0; t = time.time()
while time.time()-t < 4:
    p = recv_packet(s)
    if p[0]["type"] == "frame": n += 1; assert p[1][:2] == b"\xff\xd8"; send_packet(s, {"type": "frame_ack", "seq": p[0]["seq"]})
check("JPEG через GDI", n > 0, n); s.close()
f = T/"f.bin"; f.write_bytes(os.urandom(3_000_000)); check("файл", Path(tr.with_retries(R, lambda s: tr.send_path(s, f, {}))).read_bytes() == f.read_bytes())
s = tr.open_agent_socket(R); send_packet(s, {"type": "exec", "command": "echo Привет"}); o = recv_packet(s); check("команда", "Привет" in o[0].get("text", ""), o); srv.stop(); done()
