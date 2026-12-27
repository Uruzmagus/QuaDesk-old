# -*- coding: utf-8 -*-
"""
Интеграция с Tailscale CLI:
- Автоматический поиск всех компьютеров в сети Tailscale (tailscale status --json)
- Определение собственного Tailscale IP и имени узла
- Быстрая проверка доступности агента QuaDesk на узлах
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from src.common.lang import tr
from src.common.config import DEFAULT_PORT, DISCOVERY_TIMEOUT, get_app_data_dir
from src.common import auth
from src.common.protocol import recv_packet, send_packet


@dataclass
class TailscaleNode:
    hostname: str
    ip: str
    os_name: str
    online: bool
    is_self: bool = False
    is_manual: bool = False
    agent_online: bool = False
    screen_width: int = 1920
    screen_height: int = 1080
    bridge_ip: str = ""
    bridge_hostname: str = ""
    supports_bridge: bool = False

    @property
    def peer_id(self) -> str:
        return f"{self.ip}@{self.bridge_ip}" if self.bridge_ip else self.ip


def _saved_peers_file() -> Path:
    return get_app_data_dir() / "saved_peers.json"


def load_saved_peers() -> list[dict]:
    """Читает список вручную добавленных (локальных) компьютеров из AppData."""
    path = _saved_peers_file()
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict) and item.get("ip")]
    except Exception:
        pass
    return []


def save_manual_peer(
    ip: str,
    hostname: str,
    bridge_ip: str = "",
    bridge_hostname: str = "",
) -> None:
    """Сохраняет или обновляет вручную добавленный (или мостовой) компьютер в saved_peers.json."""
    ip = ip.strip()
    bridge_ip = bridge_ip.strip()
    bridge_hostname = bridge_hostname.strip()
    if not ip:
        return
    peers = load_saved_peers()
    updated = False
    for p in peers:
        p_ip = str(p.get("ip", "")).strip()
        p_bridge = str(p.get("bridge_ip", "")).strip()
        if p_ip == ip and p_bridge == bridge_ip:
            p["hostname"] = hostname or p.get("hostname") or ip
            if bridge_ip:
                p["bridge_ip"] = bridge_ip
                p["bridge_hostname"] = bridge_hostname or p.get("bridge_hostname") or bridge_ip
            updated = True
            break
    if not updated:
        entry = {"ip": ip, "hostname": hostname or ip}
        if bridge_ip:
            entry["bridge_ip"] = bridge_ip
            entry["bridge_hostname"] = bridge_hostname or bridge_ip
        peers.append(entry)
    try:
        _saved_peers_file().write_text(json.dumps(peers, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def remove_manual_peer(ip: str, bridge_ip: str = "") -> None:
    """Удаляет компьютер из списка сохранённых вручную или мостовых узлов."""
    ip = ip.strip()
    bridge_ip = bridge_ip.strip()
    peers = [
        p
        for p in load_saved_peers()
        if not (str(p.get("ip", "")).strip() == ip and str(p.get("bridge_ip", "")).strip() == bridge_ip)
    ]
    try:
        _saved_peers_file().write_text(json.dumps(peers, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def find_tailscale_exe() -> Optional[str]:
    """Ищет исполняемый файл tailscale.exe в системе."""
    candidates = [
        r"C:\Program Files\Tailscale\tailscale.exe",
        r"C:\Program Files (x86)\Tailscale\tailscale.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Tailscale\tailscale.exe"),
    ]
    for path in candidates:
        if os.path.isfile(path):
            return path
    return "tailscale"


def get_local_tailscale_info() -> tuple[str, str]:
    """Возвращает (hostname, tailscale_ip) текущего компьютера."""
    hostname = socket.gethostname()
    ts_exe = find_tailscale_exe()
    try:
        creation_flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        res = subprocess.run(
            [ts_exe, "ip", "-4"],
            capture_output=True,
            text=True,
            timeout=3.0,
            creationflags=creation_flags,
        )
        if res.returncode == 0 and res.stdout.strip():
            ip = res.stdout.strip().splitlines()[0].strip()
            return hostname, ip
    except Exception:
        pass

    # Fallback: ищем сетевой интерфейс 100.x.y.z
    try:
        import psutil
        for _, addrs in psutil.net_if_addrs().items():
            for addr in addrs:
                if addr.family == socket.AF_INET and addr.address.startswith("100."):
                    return hostname, addr.address
    except Exception:
        pass

    try:
        local_ip = socket.gethostbyname(hostname)
        return hostname, local_ip
    except Exception:
        return hostname, "127.0.0.1"


def probe_agent(ip: str, port: int = DEFAULT_PORT, timeout: float = DISCOVERY_TIMEOUT) -> Optional[dict]:
    """Проверяет, запущен ли агент QuaDesk по указанному IP:port."""
    try:
        with socket.create_connection((ip, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            if not send_packet(sock, {"type": "ping"}):
                return None
            resp = recv_packet(sock)
            if resp and resp[0].get("type") == "pong":
                return resp[0]
    except Exception:
        pass
    return None


def probe_via_bridge(
    bridge_ip: str,
    target_ip: str,
    port: int = DEFAULT_PORT,
    bridge_port: Optional[int] = None,
    timeout: float = 3.5,
) -> Optional[dict]:
    """Проверяет доступность агента QuaDesk (target_ip:port) через ПК-мост (bridge_ip)."""
    b_port = bridge_port or port
    try:
        with socket.create_connection((bridge_ip, b_port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            auth.login(sock, bridge_ip)
            if not send_packet(
                sock,
                {"type": "bridge_connect", "target_ip": target_ip, "target_port": port},
            ):
                return None
            resp = recv_packet(sock)
            if not resp or resp[0].get("type") != "bridge_ready":
                return None
            if not send_packet(sock, {"type": "ping"}):
                return None
            pong = recv_packet(sock)
            if pong and pong[0].get("type") == "pong":
                return pong[0]
    except Exception:
        pass
    return None


def scan_via_bridge(
    bridge_ip: str,
    port: int = DEFAULT_PORT,
    timeout: float = 15.0,
    target_port: Optional[int] = None,
) -> tuple[list[dict], list[str], str]:
    """Просит ПК-мост (bridge_ip) просканировать свою локальную сеть на наличие агентов QuaDesk."""
    try:
        with socket.create_connection((bridge_ip, port), timeout=min(4.0, timeout)) as sock:
            sock.settimeout(timeout)
            auth.login(sock, bridge_ip)
            if not send_packet(
                sock,
                {"type": "bridge_scan", "target_port": target_port or port},
            ):
                return [], [], tr("Не удалось отправить запрос сканирования мосту.")
            while True:
                resp = recv_packet(sock)
                if not resp:
                    return [], [], tr("Мост разорвал соединение. Убедитесь, что на мосте установлена новая версия QuaDesk Client.")
                hdr, _ = resp
                msg_type = hdr.get("type", "")
                if msg_type == "bridge_scan_result":
                    hosts = hdr.get("hosts") or []
                    subnets = hdr.get("subnets") or []
                    return hosts, subnets, ""
                if msg_type == "error":
                    return [], [], str(hdr.get("message") or tr("Ошибка сканирования на стороне моста."))
    except auth.AuthRequired as e:
        return [], [], str(e)
    except socket.timeout:
        return [], [], (
            tr("Истекло время ожидания ответа от моста. "
            "Если на ПК-мосте старая версия QuaDesk Client, обновите её.")
        )
    except Exception as e:
        return [], [], tr("Не удалось связаться с мостом {0}: {1}").format(bridge_ip, e)


def discover_tailscale_nodes(port: int = DEFAULT_PORT, include_self: bool = True) -> list[TailscaleNode]:
    """
    Опрашивает `tailscale status --json` и возвращает список всех узлов сети Tailscale,
    параллельно проверяя, запущен ли на них клиентский агент QuaDesk.
    """
    nodes: list[TailscaleNode] = []
    ts_exe = find_tailscale_exe()
    creation_flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

    try:
        res = subprocess.run(
            [ts_exe, "status", "--json"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=5.0,
            creationflags=creation_flags,
        )
        if res.returncode == 0 and res.stdout.strip():
            data = json.loads(res.stdout)

            # Текущий узел (Self)
            self_node = data.get("Self") or {}
            if include_self and self_node:
                ips = self_node.get("TailscaleIPs") or []
                ipv4 = next((ip for ip in ips if "." in ip), None)
                if ipv4:
                    nodes.append(
                        TailscaleNode(
                            hostname=self_node.get("HostName") or socket.gethostname(),
                            ip=ipv4,
                            os_name=self_node.get("OS") or "windows",
                            online=bool(self_node.get("Online", True)),
                            is_self=True,
                        )
                    )

            # Все пиры в Tailnet
            peers = data.get("Peer") or {}
            for _, pinfo in peers.items():
                ips = pinfo.get("TailscaleIPs") or []
                ipv4 = next((ip for ip in ips if "." in ip), None)
                if not ipv4:
                    continue
                host = pinfo.get("HostName") or pinfo.get("DNSName", "").split(".")[0] or ipv4
                nodes.append(
                    TailscaleNode(
                        hostname=host,
                        ip=ipv4,
                        os_name=pinfo.get("OS") or "windows",
                        online=bool(pinfo.get("Online", False)),
                        is_self=False,
                    )
                )
    except Exception:
        pass

    # Если Tailscale не вернул узлы, добавим хотя бы локальный ПК
    if not nodes and include_self:
        h, ip = get_local_tailscale_info()
        nodes.append(TailscaleNode(hostname=h, ip=ip, os_name="windows", online=True, is_self=True))

    # Добавляем сохранённые вручную / локальные / мостовые компьютеры, если их ещё нет в списке
    known_keys = {(n.ip, n.bridge_ip) for n in nodes}
    for sp in load_saved_peers():
        sp_ip = str(sp.get("ip", "")).strip()
        sp_bridge_ip = str(sp.get("bridge_ip", "")).strip()
        sp_bridge_host = str(sp.get("bridge_hostname", "")).strip()
        if not sp_ip or (sp_ip, sp_bridge_ip) in known_keys:
            continue
        known_keys.add((sp_ip, sp_bridge_ip))
        nodes.append(
            TailscaleNode(
                hostname=str(sp.get("hostname") or sp_ip),
                ip=sp_ip,
                os_name="windows",
                online=True,
                is_self=False,
                is_manual=True,
                bridge_ip=sp_bridge_ip,
                bridge_hostname=sp_bridge_host,
            )
        )

    # Параллельный опрос агентов на прямых узлах
    from concurrent.futures import ThreadPoolExecutor

    direct_nodes = [n for n in nodes if not n.bridge_ip]
    bridged_nodes = [n for n in nodes if n.bridge_ip]

    def _check_direct(node: TailscaleNode):
        if not node.online and not node.is_self:
            return
        info = probe_agent(node.ip, port=port)
        if info:
            node.agent_online = True
            node.supports_bridge = bool(info.get("supports_bridge", False))
            if info.get("hostname"):
                node.hostname = info["hostname"]
                if node.is_manual:
                    save_manual_peer(node.ip, node.hostname)
            node.screen_width = int(info.get("width", 1920))
            node.screen_height = int(info.get("height", 1080))
        elif node.is_manual:
            node.online = False

    if direct_nodes:
        with ThreadPoolExecutor(max_workers=10) as pool:
            list(pool.map(_check_direct, direct_nodes))

    bridge_map = {n.ip: n for n in direct_nodes}

    def _check_bridged(node: TailscaleNode):
        bridge = bridge_map.get(node.bridge_ip)
        if bridge:
            if bridge.hostname:
                node.bridge_hostname = bridge.hostname
            if not bridge.online or not bridge.agent_online:
                node.online = False
                return
        info = probe_via_bridge(node.bridge_ip, node.ip, port=port)
        if info:
            node.agent_online = True
            if info.get("hostname"):
                node.hostname = info["hostname"]
            node.screen_width = int(info.get("width", 1920))
            node.screen_height = int(info.get("height", 1080))
            save_manual_peer(
                node.ip,
                node.hostname,
                bridge_ip=node.bridge_ip,
                bridge_hostname=node.bridge_hostname,
            )
        else:
            node.online = False

    if bridged_nodes:
        with ThreadPoolExecutor(max_workers=8) as pool:
            list(pool.map(_check_bridged, bridged_nodes))

    # Сортируем: сначала с активным агентом (кроме себя в конец или начало), затем онлайн
    nodes.sort(key=lambda n: (not n.agent_online, n.is_self, not n.online, n.hostname.lower()))
    return nodes
