"""Post-DNS SSRF validation for outbound aggregator URLs (SEC-17)."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import urlparse

from app.errors import ApiError


def _is_forbidden_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_https_url_and_resolve(url: str) -> str:
    """Enforce https:// scheme and reject private/loopback/link-local/metadata IPs post-DNS (SEC-17)."""
    parsed = urlparse(url.strip())
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ApiError("VALIDATION_ERROR", "Outbound URL must use https:// with a valid hostname.", status_code=422)

    host = parsed.hostname
    port = parsed.port or 443

    # Reject raw forbidden IP literals immediately
    try:
        if _is_forbidden_ip(host):
            raise ApiError("FORBIDDEN", "Outbound URL resolves to a restricted network address.", status_code=403)
        return parsed.geturl()
    except ValueError:
        pass  # Hostname is a domain name; resolve via DNS

    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except socket.gaierror:
        raise ApiError("VALIDATION_ERROR", f"Unable to resolve hostname: {host}", status_code=422)

    if not infos:
        raise ApiError("VALIDATION_ERROR", f"No DNS records found for hostname: {host}", status_code=422)

    for info in infos:
        sockaddr = info[4]
        ip_str = sockaddr[0]
        if _is_forbidden_ip(ip_str):
            raise ApiError("FORBIDDEN", "Outbound URL resolves to a restricted network address.", status_code=403)

    return parsed.geturl()
