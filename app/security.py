from __future__ import annotations

import asyncio
import ipaddress
import re
import socket
from dataclasses import dataclass
from urllib.parse import urlparse


URL_RE = re.compile(r"https?://[^\s<>]+", re.IGNORECASE)


@dataclass(frozen=True)
class UrlCheckResult:
    ok: bool
    url: str | None = None
    reason: str | None = None


def extract_first_url(text: str) -> str | None:
    m = URL_RE.search(text or "")
    return m.group(0) if m else None


def _is_public_ip(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False

    if addr.is_private or addr.is_loopback or addr.is_link_local:
        return False
    if addr.is_reserved or addr.is_multicast or addr.is_unspecified:
        return False
    return True


async def _resolve(hostname: str) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(hostname, None, type=socket.SOCK_STREAM)
    ips: list[str] = []
    for family, _type, _proto, _canonname, sockaddr in infos:
        if family == socket.AF_INET:
            ips.append(sockaddr[0])
        elif family == socket.AF_INET6:
            ips.append(sockaddr[0])

    # unique preserve order
    seen = set()
    uniq = []
    for ip in ips:
        if ip in seen:
            continue
        seen.add(ip)
        uniq.append(ip)
    return uniq


def _host_is_obviously_local(host: str) -> bool:
    host = (host or "").strip().lower()
    if not host:
        return True
    if host in {"localhost", "localhost.localdomain"}:
        return True
    if host.endswith(".local") or host.endswith(".internal"):
        return True
    return False


async def validate_url(url: str) -> UrlCheckResult:
    try:
        p = urlparse(url)
    except Exception:
        return UrlCheckResult(ok=False, reason="bad_url")

    if p.scheme not in {"http", "https"}:
        return UrlCheckResult(ok=False, reason="bad_scheme")

    if not p.netloc:
        return UrlCheckResult(ok=False, reason="no_host")

    if p.username or p.password:
        return UrlCheckResult(ok=False, reason="userinfo_not_allowed")

    host = p.hostname
    if not host or _host_is_obviously_local(host):
        return UrlCheckResult(ok=False, reason="local_host")

    # Block direct IPs in private ranges
    try:
        ipaddress.ip_address(host)
        # host is an IP
        if not _is_public_ip(host):
            return UrlCheckResult(ok=False, reason="private_ip")
    except ValueError:
        # host is name -> resolve
        try:
            ips = await asyncio.wait_for(_resolve(host), timeout=3)
        except Exception:
            return UrlCheckResult(ok=False, reason="dns_failed")

        if not ips:
            return UrlCheckResult(ok=False, reason="dns_empty")

        if not all(_is_public_ip(ip) for ip in ips):
            return UrlCheckResult(ok=False, reason="dns_private_ip")

    # Ports: allow default or 80/443
    if p.port is not None and p.port not in {80, 443}:
        return UrlCheckResult(ok=False, reason="bad_port")

    return UrlCheckResult(ok=True, url=url)


def detect_platform(url: str) -> str:
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return "unknown"

    if "youtube.com" in host or host == "youtu.be":
        return "youtube"
    if "instagram.com" in host:
        return "instagram"
    if "facebook.com" in host or host.endswith("fb.watch"):
        return "facebook"
    if "tiktok.com" in host:
        return "tiktok"
    if "douyin.com" in host:
        return "douyin"
    if "kuaishou.com" in host or "kwai" in host:
        return "kuaishou"
    return "yt-dlp"