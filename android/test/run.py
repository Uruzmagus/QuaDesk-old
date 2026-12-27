# -*- coding: utf-8 -*-
"""Проверка сетевого кода приложения на ПК:  .venv\\Scripts\\python android/test/run.py"""
import os, sys, subprocess, tempfile, shutil, threading, socket, time
from pathlib import Path
from urllib.parse import quote
HERE = Path(__file__).resolve().parent; ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT / "tests"), str(ROOT)]
if len(sys.argv) > 2 and sys.argv[1] == "agent":  # отдельный процесс, чтобы его можно было оборвать
    from _env import *
    port = int(sys.argv[2]); setup(port, sys.argv[3])
    import numpy as np
    from src.client import agent_server, capture
    img = np.random.default_rng(1).integers(0, 255, (68, 120, 1), np.uint8).repeat(16, 0).repeat(16, 1).repeat(4, 2)[:1080, :1920].copy()
    class Fake:
        name = "TEST"
        def __init__(s, mon): s.n = 0
        def grab(s, t): s.n += 1; return np.roll(img, s.n * 6, 0), 1920, 1080
        def close(s): pass
    capture._DxgiGrabber = Fake
    agent_server.QuaDeskAgentServer(port=port).start(); time.sleep(120); os._exit(0)
from _env import *
from src.common.protocol import recv_packet, send_packet
tmp = Path(tempfile.mkdtemp(prefix="tgjvm")); lib = tmp / "json.jar"; shutil.copy(HERE / "lib/json.jar", lib)
sys.stdout.reconfigure(encoding="utf-8")
for n in ("Pc", "Wire", "Link", "Nal", "Auth", "T"): shutil.copy(HERE.parent / "src/app/quadesk" / (n + ".java"), tmp)
shutil.copy(HERE / "LinkTest.java", tmp)
subprocess.run(["javac", "-encoding", "UTF-8", "-cp", "json.jar", "-d", "c", *[f.name for f in tmp.glob("*.java")]], cwd=tmp, check=True)
WORD = "пароль Ключ 9"
def java(addr, sec, dump, *extra, first=WORD, second=""):
    return subprocess.Popen(["java", "-Duser.language=ru", "-Dfirst=" + quote(first), "-Dsecond=" + quote(second), "-cp", "json.jar;c", "app.quadesk.LinkTest", addr, str(sec), dump, *extra], cwd=tmp, stdout=subprocess.PIPE, text=True, encoding="utf-8")
def agent(port): return subprocess.Popen([sys.executable, "-B", __file__, "agent", str(port), WORD], stdout=subprocess.DEVNULL)

got = []
def fake():
    srv = socket.create_server(("127.0.0.1", 54110))
    while True:
        s, _ = srv.accept()
        def serve(s=s):
            while (p := recv_packet(s)):
                got.append(p[0])
                if p[0]["type"] == "ping": send_packet(s, {"type": "pong", "hostname": "F"})
        threading.Thread(target=serve, daemon=True).start()
threading.Thread(target=fake, daemon=True).start()
a, b = agent(54010), agent(54210); time.sleep(5)
jobs = {"новый": java("127.0.0.1:54010", 10, "a.h264"), "мост": java("127.0.0.1:54210@127.0.0.1:54210", 8, "b.h264"),
        "пароль": java("127.0.0.1:54210", 8, "c.h264", first="не тот", second=WORD),
        "без пароля": java("127.0.0.1:54210", 4, "e.h264", first=""), "ввод": java("127.0.0.1:54110", 9, "d.h264", "input")}
time.sleep(4.5); a.kill(); time.sleep(1); a = agent(54010)
res = {k: p.communicate(timeout=60)[0] for k, p in jobs.items()}
a.kill(); b.kill()
for k, t in res.items(): print("---", k); print(t.strip())
import av
def decoded(name):
    with av.open(str(tmp / name), format="h264") as c: return sum(1 for _ in c.decode(video=0))
fr = lambda k: int(res[k].split("кадров ")[1].split()[0])
check("H.264 получен и декодируется", "h264" in res["новый"] and decoded("a.h264") >= fr("новый") - 2, "%d из %d" % (decoded("a.h264"), fr("новый")))
check("переподключился после обрыва", "подключений 2" in res["новый"])
check("качество меняется на ходу", "h264 1280x720" in res["мост"], res["мост"].strip().splitlines()[-1])
check("через мост", fr("мост") > 100)
check("SPS/PPS есть", "НЕТ" not in "".join(res.values()))
check("неверный пароль: спросил и подключился с верным", "PASSWORD 127.0.0.1:54210 [Неверный пароль]" in res["пароль"] and fr("пароль") > 50, res["пароль"])
check("без пароля экран не отдаётся", "PASSWORD 127.0.0.1:54210 []" in res["без пароля"] and fr("без пароля") == 0, res["без пароля"])
check("опрос работает без пароля", "PROBE null" not in res["без пароля"])
moves = [g for g in got if g.get("action") == "move"]; rest = [g for g in got if g["type"] in ("mouse", "key") and g.get("action") != "move"]
check("движения мыши сжимаются", 1 <= len(moves) < 500 and moves[-1]["x"] == 499, "%d из 500" % len(moves))
check("порядок и текст ввода", [g.get("action") or g.get("text") or g.get("key") or g.get("combo") for g in rest] == ["down", "up", "Привет 🙂", "enter", ["ctrl", "c"], "wheel"], rest)
check("проверка связи идёт", sum(g["type"] == "ping" for g in got) >= 3)
shutil.rmtree(tmp, ignore_errors=True); done()
