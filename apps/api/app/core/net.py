import ipaddress
from functools import lru_cache

from fastapi import Request

from app.core.config import get_settings

Network = ipaddress.IPv4Network | ipaddress.IPv6Network
Address = ipaddress.IPv4Address | ipaddress.IPv6Address


@lru_cache(maxsize=8)
def parse_networks(entries: tuple[str, ...]) -> tuple[Network, ...]:
    return tuple(ipaddress.ip_network(e) for e in entries)


def _address(value: str) -> Address | None:
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return None
    return getattr(ip, "ipv4_mapped", None) or ip


def client_ip(request: Request) -> str:
    """Client IP, honouring X-Forwarded-For only when the direct peer is a trusted proxy.
    Walks the chain from the right, skipping trusted hops."""
    peer = request.client.host if request.client else "0.0.0.0"  # noqa: S104
    trusted = parse_networks(tuple(get_settings().trusted_proxies))

    def is_trusted(ip: Address | None) -> bool:
        return ip is not None and any(ip in network for network in trusted)

    if not is_trusted(_address(peer)):
        return peer
    forwarded = request.headers.get("x-forwarded-for", "")
    hops = [h.strip() for h in forwarded.split(",") if h.strip()]
    for hop in reversed(hops):
        ip = _address(hop)
        if ip is None:  # malformed: don't let free text become a rate-limit or audit key
            return peer
        if not is_trusted(ip):
            return str(ip)
    return peer


def user_agent(request: Request) -> str:
    return request.headers.get("user-agent", "")[:300]
