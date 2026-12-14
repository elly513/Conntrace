"""Connectivity probes and rule-based diagnostic checks. Read-only."""
from __future__ import annotations

import re
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from modules.dns_diagnostics import PREDEFINED_DOMAINS, DnsResult, resolve_many
from modules.network_info import IS_WINDOWS, NetworkConfig, get_network_config

PROBE_TARGETS = (
    ("Cloudflare DNS", "1.1.1.1", 443),
    ("Google DNS", "8.8.8.8", 443),
    ("Quad9 DNS", "9.9.9.9", 443),
)
SLOW_LATENCY_MS = 200.0
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class Status(str, Enum):
    CONNECTED = "Connected"
    LIMITED = "Limited connectivity"
    DISCONNECTED = "Disconnected"
    CHECKING = "Checking connection"


@dataclass
class ProbeResult:
    label: str
    host: str
    port: int
    reachable: bool
    latency_ms: float | None = None
    error: str | None = None


@dataclass
class ConnectivityReport:
    status: Status
    probes: list[ProbeResult]
    average_latency_ms: float | None
    checked_at: datetime


@dataclass
class DiagnosticCheck:
    name: str
    status: str  # Pass, Warning, Fail or Skipped
    result: str
    action: str


@dataclass
class Snapshot:
    generated_at: datetime
    config: NetworkConfig
    connectivity: ConnectivityReport
    dns_results: list[DnsResult]
    checks: list[DiagnosticCheck]


def tcp_probe(label: str, host: str, port: int, timeout: float) -> ProbeResult:
    start = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            pass
    except socket.timeout:
        return ProbeResult(label, host, port, False, error="Timed out")
    except OSError as exc:
        return ProbeResult(label, host, port, False, error=exc.strerror or str(exc))
    return ProbeResult(label, host, port, True, latency_ms=(time.perf_counter() - start) * 1000)


def run_connection_test(timeout: float = 4.0) -> ConnectivityReport:
    with ThreadPoolExecutor(max_workers=len(PROBE_TARGETS)) as pool:
        futures = [pool.submit(tcp_probe, label, host, port, timeout) for label, host, port in PROBE_TARGETS]
        probes = [future.result() for future in futures]

    reachable = [probe for probe in probes if probe.reachable]
    if len(reachable) == len(probes):
        status = Status.CONNECTED
    elif reachable:
        status = Status.LIMITED
    else:
        status = Status.DISCONNECTED

    average = None
    if reachable:
        average = sum(probe.latency_ms for probe in reachable) / len(reachable)
    return ConnectivityReport(status, probes, average, datetime.now())


def ping_host(host: str, timeout: float = 3.0) -> tuple[bool, float | None]:
    if IS_WINDOWS:
        args = ["ping", "-n", "1", "-w", str(int(timeout * 1000)), host]
    elif sys.platform == "darwin":
        args = ["ping", "-c", "1", "-W", str(int(timeout * 1000)), host]
    else:
        args = ["ping", "-c", "1", "-W", str(int(timeout)), host]
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            errors="replace",
            timeout=timeout + 3,
            creationflags=_NO_WINDOW,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False, None

    match = re.search(r"time[=<]\s*([\d.]+)\s*ms", result.stdout)
    latency = float(match.group(1)) if match else None
    return result.returncode == 0, latency


def build_checks(
    config: NetworkConfig,
    connectivity: ConnectivityReport,
    dns_results: list[DnsResult],
    timeout: float,
) -> list[DiagnosticCheck]:
    checks: list[DiagnosticCheck] = []

    if config.active_interface:
        checks.append(DiagnosticCheck(
            "Network interface", "Pass",
            f"{config.active_interface} is up with address {config.local_ipv4}",
            "No action needed.",
        ))
    else:
        checks.append(DiagnosticCheck(
            "Network interface", "Fail",
            "No active interface has a usable IPv4 address",
            "Check the cable or Wi-Fi connection and confirm the adapter is enabled in network settings.",
        ))

    online = connectivity.status is Status.CONNECTED
    if config.gateway is None:
        checks.append(DiagnosticCheck(
            "Default gateway", "Fail",
            "No default gateway is configured",
            "Renew the DHCP lease (ipconfig /renew on Windows) or set a gateway manually.",
        ))
    else:
        reachable, latency = ping_host(config.gateway, timeout)
        if reachable:
            detail = f" in {latency:.0f} ms" if latency is not None else ""
            checks.append(DiagnosticCheck(
                "Default gateway", "Pass", f"{config.gateway} replied{detail}", "No action needed.",
            ))
        else:
            checks.append(DiagnosticCheck(
                "Default gateway", "Warning" if online else "Fail",
                f"{config.gateway} did not answer ping",
                "Restart the router, check the local cable, or confirm the router permits ICMP echo requests.",
            ))

    total = len(connectivity.probes)
    reachable_count = sum(1 for probe in connectivity.probes if probe.reachable)
    if connectivity.status is Status.CONNECTED:
        checks.append(DiagnosticCheck(
            "Internet connectivity", "Pass",
            f"All {total} reference servers are reachable",
            "No action needed.",
        ))
    elif connectivity.status is Status.LIMITED:
        checks.append(DiagnosticCheck(
            "Internet connectivity", "Warning",
            f"{reachable_count} of {total} reference servers are reachable",
            "Some destinations are blocked or unstable. Check firewall, VPN or ISP routing settings.",
        ))
    else:
        checks.append(DiagnosticCheck(
            "Internet connectivity", "Fail",
            "No reference servers are reachable",
            "Confirm the cable or Wi-Fi is connected, then restart the router and modem.",
        ))

    if not dns_results:
        checks.append(DiagnosticCheck("DNS resolution", "Skipped", "No lookups were run", "Run the check again."))
    else:
        resolved = sum(1 for result in dns_results if result.success)
        if resolved == len(dns_results):
            checks.append(DiagnosticCheck(
                "DNS resolution", "Pass",
                f"{resolved} of {len(dns_results)} test domains resolved",
                "No action needed.",
            ))
        elif resolved:
            checks.append(DiagnosticCheck(
                "DNS resolution", "Warning",
                f"{resolved} of {len(dns_results)} test domains resolved",
                "Some names failed. Try a public resolver such as 1.1.1.1 or 8.8.8.8 in adapter settings.",
            ))
        else:
            checks.append(DiagnosticCheck(
                "DNS resolution", "Fail",
                "No test domains could be resolved",
                "Check DNS server settings, or switch to a public resolver such as 1.1.1.1 or 8.8.8.8.",
            ))

    if config.dns_servers:
        checks.append(DiagnosticCheck(
            "DNS configuration", "Pass",
            f"Configured servers: {', '.join(config.dns_servers[:3])}",
            "No action needed.",
        ))
    else:
        checks.append(DiagnosticCheck(
            "DNS configuration", "Warning",
            "No DNS servers were reported",
            "Verify DNS settings in the adapter properties or the DHCP configuration.",
        ))

    average = connectivity.average_latency_ms
    if average is None:
        checks.append(DiagnosticCheck("Latency", "Skipped", "No latency measurement available", "Run the check again."))
    elif average > SLOW_LATENCY_MS:
        checks.append(DiagnosticCheck(
            "Latency", "Warning",
            f"Average latency is {average:.0f} ms",
            "Look for bandwidth-heavy processes or Wi-Fi interference. A wired connection usually helps.",
        ))
    else:
        checks.append(DiagnosticCheck(
            "Latency", "Pass", f"Average latency is {average:.0f} ms", "No action needed.",
        ))
    return checks


def run_full_diagnostics(timeout: float = 4.0, include_public_ip: bool = False) -> Snapshot:
    config = get_network_config(timeout, include_public_ip)
    connectivity = run_connection_test(timeout)
    dns_results = resolve_many(PREDEFINED_DOMAINS, timeout)
    checks = build_checks(config, connectivity, dns_results, timeout)
    return Snapshot(datetime.now(), config, connectivity, dns_results, checks)
