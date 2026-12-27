from _env import *
PORT = 50880; T = setup(PORT)
import threading, time, socket, shutil
from concurrent.futures import ThreadPoolExecutor
from src.client.agent_server import QuaDeskAgentServer
from src.common import transfer as tr
from src.common.protocol import send_packet, recv_packet
srv = QuaDeskAgentServer(port=PORT, log_callback=lambda m: None); assert srv.start()
R = {"ip": "127.0.0.1", "port": PORT}; IN = T/"in"; SRC = T/"src"; SRC.mkdir()
def up(p, dest=None, cancel=None, prog=None, route=R): return tr.with_retries(route, lambda s: tr.send_path(s, p, dest or {}, prog, cancel), cancel)
files = []
for i in range(6):
    p = SRC/("файл %d.bin" % i); p.write_bytes(os.urandom(5_000_000 + i)); files.append(p)
with ThreadPoolExecutor(6) as ex: saved = list(ex.map(up, files))
check("6 файлов одновременно", all(Path(s).read_bytes() == p.read_bytes() for s, p in zip(saved, files)))
again = up(files[0]); check("одноимённый не перезаписан", again.endswith("файл 0 (2).bin") and (IN/"файл 0.bin").exists(), again)
e = SRC/"пустой.txt"; e.write_bytes(b""); check("пустой файл", Path(up(e)).stat().st_size == 0)
d = SRC/"папка"; (d/"a"/"b").mkdir(parents=True); (d/"пусто").mkdir(); (d/"a"/"b"/"x.txt").write_text("привет", "utf-8"); (d/"y.bin").write_bytes(os.urandom(700_000))
s = Path(up(d)); check("папка с вложенными и пустыми", (s/"a/b/x.txt").read_text("utf-8") == "привет" and (s/"пусто").is_dir() and (s/"y.bin").read_bytes() == (d/"y.bin").read_bytes())
# обрывы: прокси рвёт соединение каждые ~8 МБ
big = SRC/"большой.bin"; big.write_bytes(os.urandom(40_000_000)); total = [0, 0]
pl = socket.create_server(("127.0.0.1", 0))
def proxy():
    while True:
        a, _ = pl.accept(); b = socket.create_connection(("127.0.0.1", PORT)); left = [8_000_000]; total[1] += 1
        def pump(x, y, count):
            try:
                while True:
                    c = x.recv(65536)
                    if not c: break
                    y.sendall(c)
                    if count:
                        total[0] += len(c); left[0] -= len(c)
                        if left[0] < 0: break
            except OSError: pass
            for q in (x, y):
                try: q.shutdown(2)
                except OSError: pass
        threading.Thread(target=pump, args=(a, b, 1), daemon=True).start(); threading.Thread(target=pump, args=(b, a, 0), daemon=True).start()
threading.Thread(target=proxy, daemon=True).start()
tr.RETRY_DELAYS = (0.3,) * 8
s = up(big, route={"ip": "127.0.0.1", "port": pl.getsockname()[1]})
check("докачка после обрывов", Path(s).read_bytes() == big.read_bytes() and total[0] < 60_000_000, "соединений %d, послано %d МБ из 40" % (total[1], total[0]//10**6))
# подмена недокачанного куска
key = tr.transfer_key(files[1], *[tr.scan_source(files[1])[i] for i in (0, 2)]); (IN/"файл 1.bin").unlink()
(IN/("файл 1.bin.%s.tgpart" % key)).write_bytes(b"\0"*1_000_000)
check("испорченный кусок перекачан", Path(up(files[1])).read_bytes() == files[1].read_bytes())
c = threading.Event()
try: up(big, cancel=c, prog=lambda a, b: a > 5_000_000 and c.set()); check("отмена", False)
except tr.TransferCancelled: time.sleep(.5); check("отмена убирает хвост", not list(IN.glob("*.tgpart")))
for bad in ("..\\evil.txt", "../evil", "C:evil", ".."):
    s = tr.open_agent_socket(R); send_packet(s, {"type": "offer", "name": bad, "is_dir": False, "total": 1, "count": 1, "key": "abc"}); r = recv_packet(s); s.close()
    check("опасное имя %r" % bad, r and r[0]["type"] == "error")
s = tr.open_agent_socket(R); send_packet(s, {"type": "offer", "name": "d", "is_dir": True, "total": 1, "count": 1, "key": "abd"}); recv_packet(s); send_packet(s, {"type": "file", "rel": "../../evil", "size": 1}); r = recv_packet(s); s.close()
check("выход из папки", r and r[0]["type"] == "error")
try: up(e, {"dest_dir": str(T/"нет такой")}); check("нет папки", False)
except tr.TransferError as x: check("нет папки", "не существует" in str(x))
# Центр: скачивание, прямая пересылка, ретрансляция
from PyQt6.QtCore import QCoreApplication; app = QCoreApplication([])
from src.control.transfers import TransferManager
class Peer:
    def __init__(s, ip="127.0.0.1"): s.ip = ip; s.hostname = srv.hostname; s.route = dict(R, ip=ip); s.info = {"hostname": s.hostname}
    def supports(s, f): return True
m = TransferManager(); res = []; m.finished.connect(lambda t, ok: res.append((t, ok)))
def wait(n):
    t = time.time()
    while len(res) < n and time.time()-t < 15: app.processEvents(); time.sleep(.02)
dl = T/"dl"; dl.mkdir(); m.download(Peer(), str(d), str(dl)); m.download(Peer(), str(big), str(dl)); wait(2)
check("скачивание", (dl/"большой.bin").read_bytes() == big.read_bytes() and (dl/"папка/a/b/x.txt").exists(), res)
x1 = T/"x1"; x1.mkdir(); m.cross(Peer(), str(big), Peer(), {"dest_dir": str(x1)}); wait(3)
check("ретрансляция через Центр", (x1/"большой.bin").read_bytes() == big.read_bytes(), res[-1])
x2 = T/"x2"; x2.mkdir(); lan = Peer("localhost"); m.cross(Peer(), str(big), lan, {"dest_dir": str(x2)}); wait(4)
check("напрямую между ПК", (x2/"большой.bin").exists() and (x2/"большой.bin").read_bytes() == big.read_bytes(), res[-1])
class J: cancel = threading.Event(); progress = staticmethod(lambda *a: None)
wrong = Peer("localhost"); wrong.info = {"hostname": "ДРУГОЙ"}
check("чужой ПК по тому же IP отвергнут", m._push_direct(J, Peer(), str(e), wrong, {}) is False)
# старый протокол 1.x вперемешку
s = tr.open_agent_socket(R); lock = threading.Lock(); C = 256*1024
def v1(p):
    t = p.name; data = p.read_bytes(); send_packet(s, {"type": "upload_start", "transfer_id": t, "filename": "v1 "+t, "dest_dir": str(x1)}, lock=lock)
    for i in range(0, len(data), C): send_packet(s, {"type": "upload_chunk", "transfer_id": t}, data[i:i+C], lock=lock)
    send_packet(s, {"type": "upload_finish", "transfer_id": t}, lock=lock)
ts = [threading.Thread(target=v1, args=(p,)) for p in files[2:5]]; [t.start() for t in ts]; [t.join() for t in ts]; time.sleep(1)
check("старый Центр 1.x: файлы целы", all((x1/("v1 "+p.name)).read_bytes() == p.read_bytes() for p in files[2:5]))
srv.stop(); shutil.rmtree(T, ignore_errors=True); done()
