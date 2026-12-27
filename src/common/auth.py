# -*- coding: utf-8 -*-
"""
Вход по паролю. Сам пароль по сети не передаётся: агент присылает соль и случайное число,
Центр отвечает HMAC от ключа, выведенного из пароля (PBKDF2-SHA256), агент так же подтверждает себя.
Агент хранит только соль и ключ в папке, доступной администраторам и SYSTEM.
Шифрования трафика этот вход не добавляет: его даёт Tailscale.
"""

from __future__ import annotations

import ctypes
import hashlib
import hmac
import json
import os
import secrets
import subprocess
import threading
import time
from pathlib import Path

from src.common.lang import tr
from src.common.config import get_shared_settings_file
from src.common.protocol import recv_packet, send_packet

ROUNDS = 200_000
MIN_LENGTH = 6
FAILS_LIMIT, FAILS_WINDOW = 10, 600
TICKET_LIFE = 6 * 3600
DEST_FIELDS = ("dest_dir", "drop_x", "drop_y")


def derive(password: str, salt: str, rounds: int) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), rounds)


def _mac(key: bytes, who: str, nonce: str, cnonce: str) -> str:
    return hmac.new(key, ("%s|%s|%s" % (who, nonce, cnonce)).encode("ascii"), hashlib.sha256).hexdigest()


# ------------------------------------------------------------- хранение

def _secret_file() -> Path:
    return get_shared_settings_file().parent / "secure" / "auth.json"


def load_secret():
    """
    None - вход без пароля разрешён явно; иначе {"salt", "key", "rounds"}.
    Нет файла или он не читается - вход закрыт: key пустой, и ни один пароль не подойдёт.
    """
    try:
        data = json.loads(_secret_file().read_text(encoding="utf-8"))
        if data.get("open") is True:
            return None
        return {"salt": str(data["salt"]), "key": str(data["key"]), "rounds": int(data["rounds"])}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"salt": "00" * 16, "key": "", "rounds": ROUNDS}


def is_configured() -> bool:
    secret = load_secret()
    return secret is None or bool(secret["key"])


def save_password(password: str, for_user: bool = False) -> None:
    """Пустой пароль разрешает вход без пароля. for_user: агент работает без службы, от имени пользователя."""
    if password:
        if len(password) < MIN_LENGTH:
            raise ValueError("password too short")
        salt = secrets.token_hex(16)
        data = {"salt": salt, "key": derive(password, salt, ROUNDS).hex(), "rounds": ROUNDS}
    else:
        data = {"open": True}
    path = _secret_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    # Сначала права на папку, потом файл: ключ ни мгновения не лежит открытым
    if ctypes.windll.shell32.IsUserAnAdmin():
        grants = ["*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F"]
        if for_user:
            grants.append("%s\\%s:(OI)(CI)R" % (os.environ.get("USERDOMAIN", "."), os.environ["USERNAME"]))
        res = subprocess.run(["icacls", str(path.parent), "/inheritance:r", "/grant:r", *grants],
                             capture_output=True, creationflags=0x08000000)
        if res.returncode:
            raise OSError("icacls: %d" % res.returncode)
        try:
            path.unlink()  # старый файл мог остаться со своими правами
        except FileNotFoundError:
            pass
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(str(tmp), str(path))


# --------------------------------------------------------- сторона агента

class Gate:
    """Проверка входа для всех соединений одного агента."""

    def __init__(self, log):
        self._log = log
        self._lock = threading.Lock()
        self._fails: dict = {}
        self._tickets: dict = {}

    def required(self) -> bool:
        return load_secret() is not None

    def challenge(self, nonce: str) -> dict:
        secret = load_secret() or {"salt": "", "rounds": 0}
        return {"nonce": nonce, "salt": secret["salt"], "rounds": secret["rounds"],
                "unset": bool(secret["salt"]) and not secret["key"]}

    def new_ticket(self, dest: dict) -> str:
        """Пропуск только на приём файла в заданное место: Центр отдаёт его другому ПК вместо пароля."""
        ticket = secrets.token_hex(24)
        with self._lock:
            now = time.monotonic()
            self._tickets = {t: v for t, v in self._tickets.items() if v[0] > now}
            self._tickets[ticket] = (now + TICKET_LIFE, {k: dest[k] for k in DEST_FIELDS if k in dest})
        return ticket

    def ticket_dest(self, ticket: str) -> dict:
        return self._tickets.get(ticket, (0, {}))[1]

    def check(self, header: dict, nonce: str, ip: str):
        """Возвращает (права, ответ): права "" - отказ, "all" - всё, "offer" - только приём файла."""
        with self._lock:
            now = time.monotonic()
            fails = [t for t in self._fails.get(ip, ()) if now - t < FAILS_WINDOW]
            if len(fails) >= FAILS_LIMIT:
                return "", {"type": "auth_fail", "reason": "blocked"}
            ticket = str(header.get("ticket", ""))
            if ticket in self._tickets and self._tickets[ticket][0] > now:
                return "offer", {"type": "auth_ok"}
            secret = load_secret()
            if secret is None:
                return "all", {"type": "auth_ok"}
            if secret["key"]:
                key = bytes.fromhex(secret["key"])
                if header.get("type") == "auth_plain":  # страница телефона, только внутри Tailscale
                    good = hmac.compare_digest(derive(str(header.get("password", "")), secret["salt"],
                                                      secret["rounds"]), key)
                    cnonce = ""
                else:
                    cnonce = str(header.get("cnonce", ""))[:128]
                    good = cnonce.isalnum() and hmac.compare_digest(
                        _mac(key, "client", nonce, cnonce).encode(), str(header.get("mac", "")).encode("utf-8"))
                if good:
                    self._fails.pop(ip, None)
                    return "all", {"type": "auth_ok", "mac": _mac(key, "agent", nonce, cnonce)}
            if len(self._fails) > 1000:
                self._fails.clear()
            self._fails[ip] = fails + [now]
        self._log(tr("Неверный пароль: %s") % ip)
        time.sleep(1)
        return "", {"type": "auth_fail", "reason": "" if secret["key"] else "unset"}


# --------------------------------------------------------- сторона Центра

class AuthRequired(Exception):
    """Агент требует пароль. reason: "" - нет пароля, "wrong", "blocked", "unset", "fake"."""

    def __init__(self, target: str, reason: str = ""):
        super().__init__({
            "": tr("Нужен пароль для %s"), "wrong": tr("Неверный пароль для %s"),
            "blocked": tr("%s временно закрыл вход: слишком много неверных паролей. Повторите через 10 минут"),
            "unset": tr("На %s ещё не задан пароль: откройте там окно агента и нажмите «Пароль»"),
            "fake": tr("%s не подтвердил, что знает пароль. Возможно, это другой компьютер"),
        }[reason] % target)
        self.target, self.reason = target, reason


# Центр подставляет сюда функцию: peer_id -> пароль или ""
password_for = lambda peer_id: ""  # noqa: E731
_keys: dict = {}


def _key(password: str, salt: str, rounds: int) -> bytes:
    entry = (password, salt, rounds)
    if entry not in _keys:
        _keys[entry] = derive(*entry)
    return _keys[entry]


def login(sock, peer_id: str, ticket: str = "") -> None:
    """Вход на агента, если он требует пароль. Агенты TailGrid и открытые агенты поля auth не присылают."""
    if not send_packet(sock, {"type": "ping"}):
        raise ConnectionError(peer_id)
    while True:
        pkt = recv_packet(sock)
        if pkt is None:
            raise ConnectionError(peer_id)
        if pkt[0].get("type") == "pong":
            break
    ask = pkt[0].get("auth")
    if not ask:
        return
    cnonce, key = secrets.token_hex(16), None
    if ticket:
        answer = {"type": "auth", "ticket": ticket}
    else:
        password = password_for(peer_id)
        if not password:
            raise AuthRequired(peer_id)
        rounds = int(ask["rounds"])
        if not 100_000 <= rounds <= 2_000_000:  # чужой агент не должен выпросить слабый отпечаток пароля
            raise AuthRequired(peer_id, "fake")
        key = _key(password, str(ask["salt"]), rounds)
        answer = {"type": "auth", "cnonce": cnonce, "mac": _mac(key, "client", str(ask["nonce"]), cnonce)}
    reply = recv_packet(sock) if send_packet(sock, answer) else None
    if reply is None:
        raise ConnectionError(peer_id)
    if reply[0].get("type") != "auth_ok":
        raise AuthRequired(peer_id, reply[0].get("reason") or "wrong")
    if key is not None and not hmac.compare_digest(
            _mac(key, "agent", str(ask["nonce"]), cnonce).encode(), str(reply[0].get("mac", "")).encode("utf-8")):
        raise AuthRequired(peer_id, "fake")
