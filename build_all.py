# -*- coding: utf-8 -*-
"""
Сборка QuaDesk. Запуск:  .venv\\Scripts\\python build_all.py
Для Windows 7 сначала:    .venv_win7\\Scripts\\python build_win7.py

Результат в папке "release". Пакеты обновления агентов
(dist/agents/*.zip) вкладываются в установщик Центра.
"""

import json
import shutil
import subprocess
import sys
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from src.common.config import APP_VERSION
from src.common.icon_gen import generate_ico_files

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent
TEMP = ROOT / "build_temp"
DIST = ROOT / "dist"
OUT = ROOT / "release"
MARK = "quadesk_package.json"


def pyinstaller(name, script, icon, distpath, *extra):
    log = TEMP / f"{name}.log"
    args = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--windowed", f"--name={name}", f"--icon={icon}",
            f"--paths={ROOT}", f"--distpath={distpath}", f"--workpath={TEMP / name}", f"--specpath={TEMP}",
            *extra, str(ROOT / script)]
    print("Собираю", name, flush=True)
    with open(log, "w", encoding="utf-8") as fp:
        code = subprocess.run(args, cwd=str(ROOT), stdout=fp, stderr=subprocess.STDOUT).returncode
    if code:
        tail = "\n".join(log.read_text("utf-8", "replace").splitlines()[-15:])
        raise RuntimeError(f"{name}: PyInstaller завершился с кодом {code}\n{tail}")


def zip_dir(folder: Path, target: Path, *extra):
    """extra: пары (имя в архиве, файл или текст)."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for f in sorted(folder.rglob("*")):
            if f.is_file():
                zf.write(f, f.relative_to(folder).as_posix())
        for name, content in extra:
            zf.write(content, name) if isinstance(content, Path) else zf.writestr(name, content)


def installer(name, script, icon, payload, meta, *extra):
    stage = TEMP / f"stage_{name}"
    stage.mkdir(parents=True, exist_ok=True)
    meta_path = stage / "installer_meta.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    shutil.copy(payload, stage / "payload.zip")
    pyinstaller(name, script, icon, OUT, "--onefile", f"--add-data={stage / 'payload.zip'};.",
                f"--add-data={meta_path};.", "--hidden-import=win32com.client", "--hidden-import=pythoncom", *extra)


def package_mark(flavor):
    return MARK, json.dumps({"version": APP_VERSION, "flavor": flavor})


CLIENT_IMPORTS = ["--hidden-import=win32timezone", "--hidden-import=win32com.client", "--hidden-import=pythoncom",
                  "--hidden-import=servicemanager"]


def main():
    for folder in (TEMP, DIST, OUT):
        folder.mkdir(parents=True, exist_ok=True)
    icons = generate_ico_files(ROOT / "assets")
    agent_zip = DIST / "agents" / "agent-win10.zip"
    skip = ["--exclude-module=tkinter", "--exclude-module=cv2", "--exclude-module=matplotlib"]

    def client():
        pyinstaller("QuaDeskClient", "src/client/main.py", icons["client"], DIST, "--onedir",
                    "--collect-submodules=dxcam", *CLIENT_IMPORTS, *skip)
        zip_dir(DIST / "QuaDeskClient", agent_zip, package_mark("win10"),
                ("quadesk_client.ico", Path(icons["client"])))
        installer("QuaDesk-Client-Setup", "src/installer/setup_wizard.py", icons["client"], agent_zip, {
            "mode": "client", "title": "QuaDesk Client Agent",
            "exe_name": "QuaDeskClient.exe", "folder_name": "QuaDesk Client",
            "shortcut_name": "QuaDesk Client Agent", "default_autorun": True}, "--uac-admin", *skip)

    def control():
        pyinstaller("QuaDeskControl", "src/control/control_app.py", icons["control"], DIST, "--onedir",
                    "--hidden-import=win32com.client", "--hidden-import=pythoncom", *skip)

    with ThreadPoolExecutor(2) as pool:
        for job in [pool.submit(client), pool.submit(control)]:
            job.result()

    agents = [(f"agents/{p.name}", p) for p in sorted((DIST / "agents").glob("agent-*.zip"))]
    payload = TEMP / "control_payload.zip"
    zip_dir(DIST / "QuaDeskControl", payload, ("quadesk_control.ico", Path(icons["control"])), *agents)
    installer("QuaDesk-Control-Setup", "src/installer/setup_wizard.py", icons["control"], payload, {
        "mode": "control", "title": "QuaDesk Control Center",
        "exe_name": "QuaDeskControl.exe", "folder_name": "QuaDesk Control",
        "shortcut_name": "QuaDesk Control Center", "default_autorun": False}, *skip)
    print("Готово:", *(f"\n  {p.name}  {p.stat().st_size // 2 ** 20} МБ" for p in sorted(OUT.glob("*.exe"))))


if __name__ == "__main__":
    main()
