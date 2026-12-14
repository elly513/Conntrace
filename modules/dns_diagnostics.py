"""Forward DNS resolution with enforced timeouts."""
from __future__ import annotations

import re
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field

PREDEFINED_DOMAINS = (
    "google.com",
    "cloudflare.com",
    "github.com",
    "microsoft.com",
    "wikipedia.org",
    "example.com",
)

_LABEL = r"(?!-)[a-z0-9-]{1,63}(?<!-)"
_DOMAIN_RE = re.compile(rf"^(?:{_LABEL}\.)+[a-z]{{2,63}}$")
_NAME_NOT_FOUND = {socket.EAI_NONAME, 11001}  # 11001: WSAHOST_NOT_FOUND
_NO_RESPONSE = {socket.EAI_AGAIN, 11002}  # 11002: WSATRY_AGAIN


@dataclass
class DnsResult:
    domain: str
    success: bool
    addresses: list[str] = field(default_factory=list)
    elapsed_ms: float = 0.0
    error: str | None = None


def normalise_domain(text: str) -> str:
    """Accept a bare domain or a pasted URL and return the host name."""
    value = text.strip().lower()
    value = re.sub(r"^https?://", "", value)
    value = value.split("/")[0].rstrip(".")
    if not _DOMAIN_RE.match(value):
        raise ValueError("Enter a valid domain name, for example example.com")
    return value


def _describe_error(exc: socket.gaierror) -> str:
    if exc.errno in _NAME_NOT_FOUND:
        return "Domain name not found"
    if exc.errno in _NO_RESPONSE:
        return "DNS server did not respond"
    return f"Resolution failed ({exc.strerror or exc})"


def resolve_domain(domain: str, timeout: float = 4.0) -> DnsResult:
    start = time.perf_counter()
    pool = ThreadPoolExecutor(max_workers=1)
    future = pool.submit(socket.getaddrinfo, domain, 443, socket.AF_UNSPEC, socket.SOCK_STREAM)
    pool.shutdown(wait=False, cancel_futures=True)

    def elapsed() -> float:
        return (time.perf_counter() - start) * 1000

    try:
        infos = future.result(timeout=timeout)
    except FutureTimeout:
        return DnsResult(domain, False, elapsed_ms=elapsed(), error=f"No response within {timeout:g} s")
    except socket.gaierror as exc:
        return DnsResult(domain, False, elapsed_ms=elapsed(), error=_describe_error(exc))
    except OSError as exc:
        return DnsResult(domain, False, elapsed_ms=elapsed(), error=str(exc))

    addresses: list[str] = []
    for info in infos:
        ip = info[4][0]
        if ip not in addresses:
            addresses.append(ip)
    return DnsResult(domain, True, addresses, elapsed_ms=elapsed())


def resolve_many(domains: tuple[str, ...] | list[str], timeout: float = 4.0) -> list[DnsResult]:
    """Resolve several names concurrently, preserving input order."""
    if not domains:
        return []
    with ThreadPoolExecutor(max_workers=len(domains)) as pool:
        return list(pool.map(lambda name: resolve_domain(name, timeout), domains))
