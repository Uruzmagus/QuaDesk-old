from _env import *
GOOD = sys.argv[1] == "good"; PORT = 51510 if GOOD else 51520; os.environ["QUADESK_TASK"] = "QuaDeskNoSuchTask"; T = setup(PORT)
import subprocess, time, socket, shutil
from src.client import ops
from src.common import config; assert config.AGENT_TASK == "QuaDeskNoSuchTask", "тест не должен трогать настоящую задачу"
name = "TGUpd%s.exe" % ("Good" if GOOD else "Bad")
def make(folder, tag, listen):
    folder.mkdir(parents=True); src = T/(tag+".cs")
    src.write_text('using System;using System.Net;using System.Net.Sockets;class P{static void Main(){%s}}' % ('var l=new TcpListener(IPAddress.Loopback,%d);l.Start();while(true){var c=l.AcceptTcpClient();var b=System.Text.Encoding.ASCII.GetBytes("%s");c.GetStream().Write(b,0,b.Length);c.Close();}' % (PORT, tag) if listen else ''))
    subprocess.run([r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe", "/nologo", "/target:winexe", "/out:%s" % (folder/name), str(src)], check=True)
def ask():
    try:
        with socket.create_connection(("127.0.0.1", PORT), 1) as s: return s.recv(20).decode()
    except OSError: return None
app = T/"Папка с пробелом"/"QuaDesk Client"; work = app.parent/"quadesk_update_x"; make(app, "old", True); make(work/"new", "new", GOOD)
subprocess.Popen([str(app/name)]); time.sleep(1); assert ask() == "old"
sys.executable = str(app/name); ops.start_update_script(work, work/"new", app, False); time.sleep(5)
t = time.time(); want = "new" if GOOD else "old"
while time.time()-t < 50 and not (ask() == want and not work.exists()): time.sleep(1)
check("обновление" if GOOD else "откат на старую версию", ask() == want, "ответила %s" % ask()); check("хвосты убраны", not work.exists())
subprocess.run(["taskkill", "/F", "/IM", name], capture_output=True); time.sleep(.5); shutil.rmtree(T, ignore_errors=True); done()
