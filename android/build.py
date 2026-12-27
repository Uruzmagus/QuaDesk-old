# -*- coding: utf-8 -*-
"""Сборка QuaDesk.apk без Gradle:  python android/build.py [--public]
С --public список компьютеров пустой, файл QuaDesk-public.apk: только его можно выкладывать.
Список компьютеров для первого запуска берётся из `tailscale status` этого ПК."""
import json, os, secrets, shutil, subprocess, sys, tempfile, zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SDK = Path(os.environ.get("ANDROID_HOME") or Path(os.environ["LOCALAPPDATA"]) / "Android/Sdk")
BT, JAR = SDK / "build-tools/36.1.0", SDK / "platforms/android-35/android.jar"
OUT, KEYS = Path("out"), HERE / "keys"
PUBLIC = "--public" in sys.argv
APK = HERE.parent / "release" / ("QuaDesk-public.apk" if PUBLIC else "QuaDesk.apk")
# Имена, которые не нужны в списке (по одному в строке), например второй адрес того же ПК
SKIP = set((KEYS / "skip.txt").read_text("utf-8").split()) if (KEYS / "skip.txt").exists() else set()


def run(*a):
    subprocess.run([str(x) for x in a], check=True)


def pcs():
    exe = r"C:\Program Files\Tailscale\tailscale.exe"
    st = json.loads(subprocess.run([exe, "status", "--json"], capture_output=True, check=True).stdout)
    out = []
    for n in [st["Self"], *(st.get("Peer") or {}).values()]:
        name = n["DNSName"].split(".")[0]
        ip = next((i for i in n.get("TailscaleIPs") or [] if "." in i), "")
        if n.get("OS") == "windows" and ip and name not in SKIP:
            out.append({"name": name.upper(), "ip": ip, "bridge": ""})
    return sorted(out, key=lambda p: p["name"])


def main():
    # Инструменты Android не работают в папке с кириллицей, поэтому собираем копию во временной
    with tempfile.TemporaryDirectory(prefix="tgapk", ignore_cleanup_errors=True) as tmp:
        for name in ("src", "res"):
            shutil.copytree(HERE / name, Path(tmp) / name)
        shutil.copy(HERE / "AndroidManifest.xml", tmp)
        os.chdir(tmp)
        try:
            build()
        finally:
            os.chdir(HERE)


def build():
    (OUT / "classes").mkdir(parents=True); (OUT / "assets").mkdir(); KEYS.mkdir(exist_ok=True)
    (OUT / "assets/pcs.json").write_text(json.dumps([] if PUBLIC else pcs(), ensure_ascii=False), "utf-8")
    store, secret = Path("quadesk.jks"), Path("password.txt")
    if (KEYS / store).exists():
        shutil.copy(KEYS / store, store)
        shutil.copy(KEYS / secret, secret)
    else:
        secret.write_text(secrets.token_hex(16))
        run("keytool", "-genkeypair", "-keystore", store, "-storepass:file", secret, "-alias", "quadesk",
            "-keyalg", "RSA", "-keysize", "2048", "-validity", "20000", "-dname", "CN=QuaDesk")
        shutil.copy(store, KEYS / store)
        shutil.copy(secret, KEYS / secret)
    run(BT / "aapt2.exe", "compile", "--dir", "res", "-o", OUT / "res.zip")
    run(BT / "aapt2.exe", "link", "-o", OUT / "base.apk", "-I", JAR, "--manifest", "AndroidManifest.xml",
        "--min-sdk-version", "26", "--target-sdk-version", "34", "-A", OUT / "assets", OUT / "res.zip")
    run("javac", "-encoding", "UTF-8", "-Xlint:-options", "--release", "11", "-cp", JAR, "-d", OUT / "classes",
        *Path("src").rglob("*.java"))
    run(BT / "d8.bat", "--release", "--min-api", "26", "--lib", JAR, "--output", OUT, *(OUT / "classes").rglob("*.class"))
    with zipfile.ZipFile(OUT / "base.apk", "a", zipfile.ZIP_DEFLATED) as z:
        z.write(OUT / "classes.dex", "classes.dex")
    run(BT / "zipalign.exe", "-f", "-p", "4", OUT / "base.apk", OUT / "aligned.apk")
    APK.parent.mkdir(exist_ok=True)
    run(BT / "apksigner.bat", "sign", "--ks", store, "--ks-pass", "file:%s" % secret, "--out", OUT / "QuaDesk.apk", OUT / "aligned.apk")
    shutil.copy(OUT / "QuaDesk.apk", APK)
    print("Готово:", APK, APK.stat().st_size // 1024, "КБ")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
