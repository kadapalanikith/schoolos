from fastapi import Request

from app.core.config import get_settings


def client_ip(request: Request) -> str:
    """Client IP, honouring X-Forwarded-For only when the direct peer is a trusted proxy.
    Walks the chain from the right, skipping trusted hops."""
    peer = request.client.host if request.client else "0.0.0.0"  # noqa: S104
    trusted = set(get_settings().trusted_proxies)
    if peer not in trusted:
        return peer
    forwarded = request.headers.get("x-forwarded-for", "")
    hops = [h.strip() for h in forwarded.split(",") if h.strip()]
    for hop in reversed(hops):
        if hop not in trusted:
            return hop
    return peer


def user_agent(request: Request) -> str:
    return request.headers.get("user-agent", "")[:300]
