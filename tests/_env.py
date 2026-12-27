"""Изолированное окружение: свой порт, свои настройки, своя папка."""
import os, sys, tempfile
from pathlib import Path
def setup(port, password=""):
    os.environ["QUADESK_PORT"] = str(port); os.environ.setdefault("QUADESK_LANG", "ru")
    tmp = Path(tempfile.mkdtemp(prefix="tg_test_"))
    os.environ["QUADESK_DATA"] = str(tmp / "data"); os.environ["LOCALAPPDATA"] = str(tmp / "local")
    (tmp / "in").mkdir()
    sys.path.insert(0, str(Path(__file__).resolve().parents[1])); sys.stdout.reconfigure(encoding="utf-8")
    from src.common.config import save_agent_settings
    from src.common import auth
    auth.save_password(password)
    save_agent_settings(auto_clipboard_on_receive=False, incoming_dir=str(tmp / "in"), allow_control=False)
    return tmp
fails = []
def check(name, ok, extra=""):
    print(("ok   " if ok else "FAIL ") + name, extra); 
    if not ok: fails.append(name)
def done():
    print("ИТОГ:", "провалено %s" % fails if fails else "всё прошло"); sys.stdout.flush(); os._exit(bool(fails))
