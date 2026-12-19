"""Destination policy: only public, approved HTTP(S) hosts may be reached."""
from __future__ import annotations

import ipaddress
import socket
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

Resolver = Callable[..., Sequence[tuple[object, ...]]]


class EgressError(RuntimeError):
    """An outbound request violates policy or cannot complete safely."""


@dataclass(frozen=True, slots=True)
class EgressDecision:
    url: str
    hostname: str
    port: int
    addresses: tuple[str, ...]
    local: bool


class EgressPolicy:
    """Validate a destination and return the addresses allowed for connection."""

    def __init__(self, *, resolver: Resolver | None = None) -> None:
        self._resolver = resolver or socket.getaddrinfo

    def authorize(
        self,
        url: str,
        *,
        approved: bool,
        allow_loopback: bool = False,
    ) -> EgressDecision:
        parsed = urlsplit(str(url).strip())
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise EgressError("Outbound destinations must use a complete HTTP or HTTPS URL.")
        if parsed.username or parsed.password:
            raise EgressError("Outbound URLs cannot contain credentials.")
        hostname = parsed.hostname.rstrip(".").casefold()
        local_name = hostname == "localhost" or hostname.endswith((".localhost", ".local"))
        if local_name and not allow_loopback:
            raise EgressError("Local and private outbound destinations are blocked.")
        try:
            port = parsed.port or (443 if parsed.scheme == "https" else 80)
        except ValueError as exc:
            raise EgressError("Outbound URL has an invalid port.") from exc
        try:
            literal = ipaddress.ip_address(hostname)
            addresses = [literal]
        except ValueError:
            try:
                answers = self._resolver(hostname, port, type=socket.SOCK_STREAM)
            except OSError as exc:
                raise EgressError("Outbound hostname could not be resolved.") from exc
            addresses = []
            for answer in answers:
                sockaddr = answer[4] if len(answer) > 4 else None
                if sockaddr:
                    address = ipaddress.ip_address(str(sockaddr[0]).split("%", 1)[0])
                    if address not in addresses:
                        addresses.append(address)
        if not addresses:
            raise EgressError("Outbound hostname returned no usable addresses.")
        # An IPv6 form that wraps an IPv4 address (::ffff:a.b.c.d, 6to4, NAT64)
        # is judged by the IPv4 address inside it, so it cannot reach a
        # private or loopback host through a gateway.
        addresses = [_unwrap_embedded_ipv4(address) for address in addresses]
        is_loopback = all(address.is_loopback for address in addresses)
        if is_loopback:
            if not allow_loopback:
                raise EgressError("Loopback outbound destinations are blocked for this feature.")
        elif any(not address.is_global or address.is_multicast for address in addresses):
            raise EgressError("Private, link-local, reserved, multicast, and mixed DNS destinations are blocked.")
        elif not approved:
            raise PermissionError(f"Outbound access to '{hostname}' requires explicit approval.")
        clean_url = urlunsplit((parsed.scheme, parsed.netloc, parsed.path or "/", parsed.query, ""))
        return EgressDecision(
            url=clean_url,
            hostname=hostname,
            port=port,
            addresses=tuple(str(address) for address in addresses),
            local=is_loopback,
        )


_NAT64_PREFIX = ipaddress.ip_network("64:ff9b::/96")
_SIX_TO_FOUR = ipaddress.ip_network("2002::/16")


def _unwrap_embedded_ipv4(address: ipaddress.IPv4Address | ipaddress.IPv6Address):
    if isinstance(address, ipaddress.IPv6Address):
        if address.ipv4_mapped is not None:
            return address.ipv4_mapped
        if address in _NAT64_PREFIX:
            return ipaddress.IPv4Address(int(address) & 0xFFFFFFFF)
        if address in _SIX_TO_FOUR:
            return ipaddress.IPv4Address((int(address) >> 80) & 0xFFFFFFFF)
    return address
