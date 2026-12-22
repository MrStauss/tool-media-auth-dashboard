"""SSRF guards for personal URL checks. Blocks local, private, and reserved targets."""

from __future__ import annotations

import ipaddress
import socket
from typing import Iterable, List
from urllib.parse import urlparse

from fastapi import HTTPException

BLOCKED_HOSTS = {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
}


def _is_blocked_ip(value: str) -> bool:
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return True
    if address.version == 6 and address.ipv4_mapped is not None:
        return _is_blocked_ip(str(address.ipv4_mapped))
    return bool(
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
        or address.is_multicast
        or (address.version == 4 and address in ipaddress.ip_network("169.254.0.0/16"))
        or (address.version == 4 and address in ipaddress.ip_network("100.64.0.0/10"))
    )


def resolve_host(hostname: str) -> List[str]:
    try:
        infos = socket.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
    except socket.gaierror as exc:
        raise HTTPException(status_code=400, detail="Could not resolve that host.") from exc
    addresses: List[str] = []
    for info in infos:
        ip = info[4][0]
        if ip not in addresses:
            addresses.append(ip)
    if not addresses:
        raise HTTPException(status_code=400, detail="Could not resolve that host.")
    return addresses


def validate_public_url(url: str) -> str:
    raw = (url or "").strip()
    parsed = urlparse(raw)
    if parsed.scheme not in {"http", "https"}:
        raise HTTPException(
            status_code=400,
            detail="Only http:// and https:// links can be checked.",
        )
    if parsed.username or parsed.password:
        raise HTTPException(status_code=400, detail="Links with embedded credentials are not allowed.")
    hostname = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hostname:
        raise HTTPException(status_code=400, detail="That link is missing a host.")
    if hostname in BLOCKED_HOSTS or hostname.endswith(".localhost"):
        raise HTTPException(status_code=400, detail="Local or private network links are blocked.")
    try:
        literal = ipaddress.ip_address(hostname)
    except ValueError:
        literal = None
    addresses = [str(literal)] if literal is not None else resolve_host(hostname)
    blocked = [ip for ip in addresses if _is_blocked_ip(ip)]
    if blocked:
        raise HTTPException(
            status_code=400,
            detail="Local, private, link-local, or reserved network links are blocked.",
        )
    return raw


def assert_safe_redirect(url: str) -> str:
    return validate_public_url(url)


def blocked_addresses(addresses: Iterable[str]) -> List[str]:
    return [ip for ip in addresses if _is_blocked_ip(ip)]
