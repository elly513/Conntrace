"""Read-only gathering of local network configuration."""
from __future__ import annotations

import ipaddress
import re
import socket
import subprocess
import sys
import urllib.request
from dataclasses import dataclass, field

import psutil

IS_WINDOWS = sys.platform.startswith("win")
PUBLIC_IP_SERVICE = "https://api.ipify.org"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


@dataclass
class InterfaceInfo:
    name: str
    is_up: bool
    speed_mbps: int
    mac: str | None = None
    ipv4: list[str] = field(default_factory=list)
    ipv6: list[str] = field(default_factory=list)
    bytes_sent: int = 0
    bytes_recv: int = 0


@dataclass
class NetworkConfig:
    hostname: str
    local_ipv4: str | None
    active_interface: str | None
    gateway: str | None
    dns_servers: list[str]
    interfaces: list[InterfaceInfo]
    public_ip: str | None = None
    public_ip_note: str = "Not requested"


def format_bytes(value: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024:
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TB"


def _run(args: list[str], timeout: float = 5.0) -> str:
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout,
            creationflags=_NO_WINDOW,
            check=False,
        )
        return result.stdout or ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _is_ip(text: str) -> bool:
    try:
        ipaddress.ip_address(text)
        return True
    except ValueError:
        return False


def get_interfaces() -> list[InterfaceInfo]:
    addresses = psutil.net_if_addrs()
    stats = psutil.net_if_stats()
    counters = psutil.net_io_counters(pernic=True)
    interfaces: list[InterfaceInfo] = []

    for name, entries in sorted(addresses.items()):
        stat = stats.get(name)
        io = counters.get(name)
        info = InterfaceInfo(
            name=name,
            is_up=bool(stat and stat.isup),
            speed_mbps=stat.speed if stat else 0,
            bytes_sent=io.bytes_sent if io else 0,
            bytes_recv=io.bytes_recv if io else 0,
        )
        for entry in entries:
            if entry.family == socket.AF_INET:
                info.ipv4.append(entry.address)
            elif entry.family == socket.AF_INET6:
                info.ipv6.append(entry.address.split("%")[0])
            elif entry.family == psutil.AF_LINK:
                info.mac = entry.address
        interfaces.append(info)
    return interfaces


def get_local_ipv4() -> str | None:
    """Return the address the OS would use for outbound traffic. Sends no packets."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(1.0)
            sock.connect(("192.0.2.1", 9))
            return sock.getsockname()[0]
    except OSError:
        return None


def get_default_gateway() -> str | None:
    if IS_WINDOWS:
        text = _run(["ipconfig"])
        match = re.search(r"Default Gateway[ .]*:\s*((?:\d{1,3}\.){3}\d{1,3})", text)
        return match.group(1) if match else None

    text = _run(["ip", "route", "show", "default"])
    match = re.search(r"default via (\S+)", text)
    if match:
        return match.group(1)

    text = _run(["route", "-n", "get", "default"])
    match = re.search(r"gateway:\s*(\S+)", text)
    return match.group(1) if match else None


def _parse_windows_dns(text: str) -> list[str]:
    servers: list[str] = []
    collecting = False
    for line in text.splitlines():
        if "DNS Servers" in line:
            collecting = True
            value = line.split(":", 1)[-1].strip()
            if _is_ip(value):
                servers.append(value)
            continue
        if collecting:
            value = line.strip()
            if value and _is_ip(value):
                servers.append(value)
            else:
                collecting = False
    return list(dict.fromkeys(servers))


def get_dns_servers() -> list[str]:
    if IS_WINDOWS:
        return _parse_windows_dns(_run(["ipconfig", "/all"]))
    try:
        with open("/etc/resolv.conf", encoding="utf-8", errors="replace") as handle:
            servers = [
                parts[1]
                for parts in (line.split() for line in handle)
                if len(parts) >= 2 and parts[0] == "nameserver" and _is_ip(parts[1])
            ]
    except OSError:
        return []
    return list(dict.fromkeys(servers))


def get_public_ip(timeout: float = 4.0) -> tuple[str | None, str]:
    """Ask the public IP service for this machine's external address."""
    try:
        request = urllib.request.Request(PUBLIC_IP_SERVICE, headers={"User-Agent": "ConnTrace/1.0"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            ip = response.read(64).decode("ascii", "ignore").strip()
        ipaddress.ip_address(ip)
        return ip, "Retrieved from api.ipify.org"
    except (OSError, ValueError) as exc:
        reason = "timed out" if isinstance(exc, socket.timeout) else "unavailable"
        return None, f"Lookup {reason}"


def get_network_config(timeout: float = 4.0, include_public_ip: bool = False) -> NetworkConfig:
    interfaces = get_interfaces()
    local_ip = get_local_ipv4()
    active = next(
        (iface.name for iface in interfaces if local_ip and local_ip in iface.ipv4 and iface.is_up),
        None,
    )
    config = NetworkConfig(
        hostname=socket.gethostname(),
        local_ipv4=local_ip,
        active_interface=active,
        gateway=get_default_gateway(),
        dns_servers=get_dns_servers(),
        interfaces=interfaces,
    )
    if include_public_ip:
        config.public_ip, config.public_ip_note = get_public_ip(timeout)
    else:
        config.public_ip_note = "Lookup disabled in Settings"
    return config

