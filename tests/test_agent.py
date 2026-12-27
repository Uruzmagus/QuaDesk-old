from _env import *
PORT = 50990; T = setup(PORT)
import threading, time, socket, base64, json, struct, urllib.request, ctypes, shutil
from src.client import agent_server, web, desktop, ops
from src.common import transfer as tr
from src.common.config import save_agent_settings
from src.common.protocol import *
logs = []; srv = agent_server.QuaDeskAgentServer(port=PORT, log_callback=logs.append); assert srv.start()
R = {"ip": "127.0.0.1", "port": PORT}
def conn(): s = tr.open_agent_socket(R); s.settimeout(8); return s
s = conn(); send_packet(s, {"type": "ping"}); h = recv_packet(s)[0]
check("ping", h["type"] == "pong" and "h264" in h["features"] and "audio" in h["features"], (h["version"], h["features"], h["macs"]))
send_packet(s, {"type": "start_stream", "fps": 60, "quality": 80, "max_width": 0, "codecs": ["h264"], "client_cursor": True, "stats": True}); send_packet(s, {"type": "audio", "on": True})
import av
dec = av.CodecContext.create("h264", "r"); kinds = {}; t0 = time.time(); by = 0; bad = 0; k = 0
while time.time()-t0 < 5:
    p = recv_packet(s); kinds[p[0]["type"]] = kinds.get(p[0]["type"], 0)+1
    if p[0]["type"] == "frame":
        by += len(p[1]); k += p[0]["key"]; f = dec.decode(av.Packet(p[1])); bad += not f; send_packet(s, {"type": "frame_ack", "seq": p[0]["seq"]})
check("видео H.264", kinds.get("frame", 0) > 5 and not bad and p[0], "%s, %d кбит/с, ключевых %d" % (kinds, by*8/5000, k))
check("размер родной", (f[0].width if f else dec.width) == h["width"])
# узкий канал: подтверждения с задержкой
send_packet(s, {"type": "update_stream", "max_width": 1280}); t0 = time.time(); got = None
while time.time()-t0 < 4:
    p = recv_packet(s)
    if p[0]["type"] == "frame":
        got = p[0]["scaled_w"]; send_packet(s, {"type": "frame_ack", "seq": p[0]["seq"]})
check("смена размера на лету", got == 1280, got); s.close(); time.sleep(.5)
check("захват освобождён", not srv.capture._sources and not srv.sessions, (srv.capture._sources, srv.sessions))
s = conn(); send_packet(s, {"type": "start_stream", "fps": 14, "quality": 68, "max_width": 1280}); p = recv_packet(s)
check("старый Центр получает JPEG", p[0]["type"] == "frame" and p[1][:2] == b"\xff\xd8" and p[0]["key"]); s.close()
def ex(cmd, shell="cmd", **k):
    s = conn(); s.settimeout(20); send_packet(s, dict({"type": "exec", "command": cmd, "shell": shell}, **k)); out = ""
    while True:
        p = recv_packet(s)
        if p is None: return out, None
        if p[0]["type"] == "exec_out": out += p[0]["text"]
        else: s.close(); return out, p[0]
o, e = ex('echo Привет "мир" & exit /b 3'); check("cmd", 'Привет "мир"' in o and e["code"] == 3, (o, e))
o, e = ex("Write-Output 'Ёлка'; 2+2", "powershell"); check("powershell", "Ёлка" in o and "4" in o, (o, e))
t = time.time(); o, e = ex("ping -n 30 127.0.0.1", timeout=2); check("таймаут команды", e["reason"] == "timeout" and time.time()-t < 6)
check("LAN без галочки отклонён", not ops.is_admin_origin("192.168.0.5", False) and ops.is_admin_origin("192.168.0.5", True) and ops.is_admin_origin("100.97.1.1", False))
# ввод: F24 ничего не делает в программах
s = conn(); send_packet(s, {"type": "key", "vk": 0x87, "action": "down"}); time.sleep(.3); check("ввод запрещён настройкой", not desktop.is_down(0x87))
save_agent_settings(allow_control=True); time.sleep(1.2)
send_packet(s, {"type": "key", "vk": 0x87, "action": "down"}); time.sleep(.3); d = desktop.is_down(0x87); send_packet(s, {"type": "key", "vk": 0x87, "action": "up"}); time.sleep(.3); check("клавиша вниз/вверх", d and not desktop.is_down(0x87))
save_agent_settings(allow_control=False)
send_packet(s, {"type": "list_dir", "path": str(T)}); p = recv_packet(s); check("список папки", p[0]["type"] == "dir_listing" and any(x["name"] == "in" for x in p[0]["entries"])); s.close()
s = conn(); send_packet(s, {"type": "bridge_connect", "target_ip": "127.0.0.1", "target_port": PORT}); a = recv_packet(s); send_packet(s, {"type": "ping"}); b = recv_packet(s); check("мост", a[0]["type"] == "bridge_ready" and b[0]["type"] == "pong"); s.close()
s = conn(); send_packet(s, {"type": "update"}); check("обновление из исходников отклонено", recv_packet(s)[0]["type"] == "error"); s.close()
srv.stop(); shutil.rmtree(T, ignore_errors=True); done()
