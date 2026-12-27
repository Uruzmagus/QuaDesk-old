"""Вход по паролю: мост, пропуск на файл, блокировка подбора, страница телефона.
Опасные операции агенту не посылаются: решение "пустить или нет" проверяется на заглушке без обработчиков."""
from _env import *
PORT = 52110; T = setup(PORT, "верный пароль 1")
import threading, time, socket, json, types
from src.client import agent_server, web, ops
from src.common import auth, transfer as tr
from src.common.config import get_shared_settings_file
from src.common.protocol import *
# решение на заглушке
sent = []; stub = types.SimpleNamespace(role="solo", gate=auth.Gate(lambda m: None), log=lambda m: None)
KINDS = sorted(set(ops.ONE_SHOT) | set(agent_server.USER_MESSAGES) | {"start_stream", "update_stream", "mouse", "key", "audio", "wol", "bridge_scan", "bridge_connect", "ticket", "frame_ack", "request_keyframe", "stop_stream", "", "status", "all"})
def decide(rights):
    out = []
    for k in KINDS:
        q = agent_server.ClientSession(None, ("10.0.0.9", 1), stub); q.send = lambda h, p=b"": sent.append(h) or True
        if rights: q.rights = rights
        if q._allowed(k, {}): out.append(k)
    return out
check("до входа закрыто всё", decide("") == [], decide("")); check("пропуск открывает только приём файла", decide("offer") == ["offer"], decide("offer")); check("отказ сообщается", sent and all(h.get("code") == "auth" for h in sent)); check("окно в трее - ничего", decide("status") == [])
logs = []; srv = agent_server.QuaDeskAgentServer(port=PORT, log_callback=logs.append); assert srv.start()
R = {"ip": "127.0.0.1", "port": PORT}; pw = {"v": ""}; auth.password_for = lambda pid: pw["v"]
def raw(): s = socket.create_connection(("127.0.0.1", PORT)); s.settimeout(6); return s
text = (get_shared_settings_file().parent / "secure/auth.json").read_text(); check("пароля нет в файле", "верный" not in text and json.loads(text)["rounds"] >= 200000)
s = raw(); send_packet(s, {"type": "ping"}); p = recv_packet(s)[0]
check("до входа только имя и вопрос", p["auth"]["nonce"] and "macs" not in p and "special_folders" not in p and "password" in p["features"], sorted(p))
send_packet(s, {"type": "start_stream"}); r = recv_packet(s)[0]; check("экран без пароля закрыт", r.get("code") == "auth", r); s.close()
s = raw(); s.sendall(HEADER_STRUCT.pack(200000, 0) + b"{}"); s.settimeout(3)
try: r = s.recv(10)
except ConnectionError: r = b""
check("большой пакет до входа отклонён", r == b""); s.close()
def reason():
    try: tr.open_agent_socket(R).close(); return "ok"
    except tr.PasswordNeeded as e: return e.reason
check("пароль нужен", reason() == ""); pw["v"] = "неверный"; check("неверный", reason() == "wrong"); pw["v"] = "верный пароль 1"; check("верный", reason() == "ok")
s = tr.open_agent_socket(R); send_packet(s, {"type": "ping"}); p = recv_packet(s)[0]; check("после входа всё видно", "auth" not in p and "special_folders" in p)
send_packet(s, {"type": "start_stream", "fps": 10}); check("экран", any(recv_packet(s)[0]["type"] == "frame" for _ in range(20))); s.close()
s = raw(); send_packet(s, {"type": "ping"}); a = recv_packet(s)[0]["auth"]; key = auth.derive(pw["v"], a["salt"], a["rounds"]); m = {"type": "auth", "cnonce": "ab", "mac": auth._mac(key, "client", a["nonce"], "ab")}
send_packet(s, m); ok1 = recv_packet(s)[0]["type"]; s.close(); s = raw(); send_packet(s, m); ok2 = recv_packet(s)[0]["type"]; s.close(); check("подслушанный ответ второй раз не подходит", (ok1, ok2) == ("auth_ok", "auth_fail"), (ok1, ok2))
def fake(ls):
    c, _ = ls.accept(); recv_packet(c); send_packet(c, {"type": "pong", "auth": a}); recv_packet(c); send_packet(c, {"type": "auth_ok", "mac": "00"}); time.sleep(1)
ls = socket.create_server(("127.0.0.1", 0)); threading.Thread(target=fake, args=(ls,), daemon=True).start()
try: tr.open_agent_socket({"ip": "127.0.0.1", "port": ls.getsockname()[1]}); r = "ok"
except tr.PasswordNeeded as e: r = e.reason
check("самозванец распознан", r == "fake", r)
B = dict(R, bridge_ip="127.0.0.1", bridge_port=PORT); f = T / "f.bin"; f.write_bytes(os.urandom(700_000))
got = Path(tr.with_retries(B, lambda s: tr.send_path(s, f, {}))); check("файл через мост с паролем", got.read_bytes() == f.read_bytes())
(T / "right").mkdir(); (T / "wrong").mkdir()
s = tr.open_agent_socket(R); send_packet(s, {"type": "ticket", "dest": {"dest_dir": str(T / "right")}}); t = recv_packet(s)[0]["ticket"]; s.close(); pw["v"] = ""
RT = dict(R, ticket=t); got = Path(tr.with_retries(RT, lambda s: tr.send_path(s, f, {"dest_dir": str(T / "wrong")}))); check("по пропуску файл попал куда велел Центр", got.parent == T / "right", got)
pw["v"] = "верный пароль 1"; s = tr.open_agent_socket(R); pw["v"] = ""; send_packet(s, {"type": "push", "path": str(f), "route": RT, "dest": {}, "expect": srv.hostname}); s.settimeout(20); r = {}
while r.get("type") not in ("done", "error", "unreachable"): r = recv_packet(s)[0]
check("прямая передача по пропуску", r["type"] == "done", r); s.close()
w = web.WebRemote(srv, "127.0.0.1", PORT + 2); assert w.start()
c = socket.create_connection(("127.0.0.1", PORT + 2)); c.settimeout(8); h = "127.0.0.1:%d" % (PORT + 2)
c.sendall(("GET /ws HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nOrigin: http://%s\r\nSec-WebSocket-Key: x\r\n\r\n" % (h, h)).encode()); b = b""
while b"\r\n\r\n" not in b: b += c.recv(1)
def tx(o): d = json.dumps(o, ensure_ascii=False).encode(); assert len(d) < 126; c.sendall(bytes([0x81, 0x80 | len(d)]) + b"\0\0\0\0" + d)
def rx():
    n = recv_exact(c, 2)[1]; n = int.from_bytes(recv_exact(c, 2), "big") if n == 126 else int.from_bytes(recv_exact(c, 8), "big") if n == 127 else n; d = recv_exact(c, n); return json.loads(d[8:8+int.from_bytes(d[:4], "big")])
tx({"type": "start_stream"}); r = rx(); check("страница без пароля закрыта", r.get("code") == "auth", r); tx({"type": "auth_plain", "password": "нет"}); r1 = rx(); tx({"type": "auth_plain", "password": "верный пароль 1"}); r2 = rx(); tx({"type": "start_stream", "fps": 5}); r3 = [rx()["type"] for _ in range(3)]
check("страница: неверный, верный, экран", (r1["type"], r2["type"]) == ("auth_fail", "auth_ok") and "frame" in r3, (r1, r2, r3)); c.close(); w.stop()
s = raw(); send_packet(s, {"type": "auth_plain", "password": "верный пароль 1"}); send_packet(s, {"type": "ping"}); r = recv_packet(s)[0]; check("открытым текстом вне страницы не принимаем", r["type"] == "pong" and "auth" in r); s.close()
s = raw(); send_packet(s, {"type": "subscribe_status"}); r = recv_packet(s)[0]; check("трей видит состояние без пароля", r["type"] == "status", r); s.close()
pw["v"] = "x" * 8; rs = [reason() for _ in range(11)]; pw["v"] = "верный пароль 1"; check("подбор блокируется", "blocked" in rs and reason() == "blocked", rs)
srv.gate._fails.clear(); check("после паузы вход снова работает", reason() == "ok")
os.rename(auth._secret_file(), T / "auth.bak"); check("без файла вход закрыт", reason() == "unset" and not auth.is_configured()); srv.gate._fails.clear()
auth.save_password(""); check("явно без пароля - открыт", reason() == "ok"); srv.stop(); done()
