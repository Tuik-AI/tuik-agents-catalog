"""Canonical SSRF IP and host validation shared by the guard hook and plugins."""

from __future__ import annotations

import ipaddress
import socket

LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})
BLOCKED_HOST_SUFFIXES = (
    ".local",
    ".internal",
    ".localhost",
    ".home.arpa",
    ".svc",
    ".cluster.local",
)
BLOCKED_NETWORKS = tuple(
    ipaddress.ip_network(cidr)
    for cidr in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "224.0.0.0/4",
        "240.0.0.0/4",
        "::/128",
        "::1/128",
        "64:ff9b::/96",
        "64:ff9b:1::/48",
        "fc00::/7",
        "fe80::/10",
        "ff00::/8",
    )
)
_BLOCKED_IP_FLAGS = (
    "is_private",
    "is_loopback",
    "is_link_local",
    "is_reserved",
    "is_multicast",
    "is_unspecified",
)


def _embedded_ipv4_addrs(ip: ipaddress.IPv6Address) -> tuple[ipaddress.IPv4Address, ...]:
    addrs: list[ipaddress.IPv4Address] = []
    if ip.ipv4_mapped is not None:
        addrs.append(ip.ipv4_mapped)
    if ip.sixtofour is not None:
        addrs.append(ip.sixtofour)
    if ip.teredo is not None:
        addrs.extend(ip.teredo)
    return tuple(addrs)


def _ip_has_blocked_flag(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    return (not ip.is_global) or any(getattr(ip, flag) for flag in _BLOCKED_IP_FLAGS)


def is_blocked_ip_address(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Return True if an IPv4/IPv6 address (or embedded IPv4) is non-public or reserved."""
    if _ip_has_blocked_flag(ip):
        return True
    if any(ip.version == net.version and ip in net for net in BLOCKED_NETWORKS):
        return True
    if isinstance(ip, ipaddress.IPv6Address):
        return any(is_blocked_ip_address(v4) for v4 in _embedded_ipv4_addrs(ip))
    return False


def _resolved_ips_blocked(bare_host: str) -> bool:
    try:
        infos = socket.getaddrinfo(bare_host, None)
    except OSError:
        return True
    if not infos:
        return True
    for info in infos:
        literal = str(info[4][0]).split("%", 1)[0]
        try:
            addr = ipaddress.ip_address(literal)
        except ValueError:
            return True
        if is_blocked_ip_address(addr):
            return True
    return False


def is_blocked_host(host: str) -> bool:
    """Return True if a hostname or IP literal resolves to any non-public network."""
    bare = (host or "").strip().lower().rstrip(".").strip("[]").split("%", 1)[0]
    if not bare or bare in LOCAL_HOSTS or bare.endswith(BLOCKED_HOST_SUFFIXES):
        return True
    try:
        return is_blocked_ip_address(ipaddress.ip_address(bare))
    except ValueError:
        return _resolved_ips_blocked(bare)
