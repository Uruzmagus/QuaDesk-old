# -*- coding: utf-8 -*-
"""
Агент для Windows 7 (32/64 бит). Запуск из Python 3.8 x86 с PyInstaller 5.13.2:
  .venv_win7\\Scripts\\python build_win7.py
"""

import sys
from pathlib import Path

import build_all as b

UCRT = Path(r"C:\Program Files (x86)\Windows Kits\10\Redist\ucrt\DLLs\x86")


def main():
    if sys.version_info[:2] != (3, 8):
        raise SystemExit("Нужен Python 3.8, запущен %s" % sys.version.split()[0])
    for folder in (b.TEMP, b.DIST, b.OUT):
        folder.mkdir(parents=True, exist_ok=True)
    icons = b.generate_ico_files(b.ROOT / "assets")
    # App-local Universal CRT: на чистой Windows 7 его может не быть
    crt = ["--add-binary=%s;." % dll for dll in sorted(UCRT.glob("*.dll"))]
    if not crt:
        print("ВНИМАНИЕ: UCRT x86 не найден, на Windows 7 без KB2999226 агент не запустится")
    b.pyinstaller("QuaDeskClient-Win7", "src/client/main_win7.py", icons["client"], b.DIST, "--onedir",
                  "--hidden-import=pystray._win32", "--hidden-import=tkinter", *b.CLIENT_IMPORTS, *crt)
    agent_zip = b.DIST / "agents" / "agent-win7.zip"
    b.zip_dir(b.DIST / "QuaDeskClient-Win7", agent_zip, b.package_mark("win7"),
              ("quadesk_client.ico", Path(icons["client"])))
    b.installer("QuaDesk-Client-Win7-Setup", "src/installer/setup_wizard_win7.py", icons["client"], agent_zip, {
        "mode": "client", "title": "QuaDesk Client Agent (Win7)",
        "exe_name": "QuaDeskClient-Win7.exe", "folder_name": "QuaDesk Client Win7",
        "shortcut_name": "QuaDesk Client Agent (Win7)", "default_autorun": True}, "--uac-admin", *crt)
    print("Готово")


if __name__ == "__main__":
    main()
