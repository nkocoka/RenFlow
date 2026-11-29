"""Helpers for reporting the address a RenFlow server is reachable on."""

from __future__ import annotations

import socket


def is_wildcard(host: str) -> bool:
    return host.strip() in {"", "0.0.0.0", "::"}


def lan_ipv4_addresses() -> list[str]:
    """Return likely LAN IPv4 addresses without making an external request."""

    addresses: set[str] = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("8.8.8.8", 80))
            address = probe.getsockname()[0]
        if address and not address.startswith("127."):
            addresses.add(address)
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            address = info[4][0]
            if address and not address.startswith("127.") and address != "0.0.0.0":
                addresses.add(address)
    except OSError:
        pass
    return sorted(addresses)


def wildcard_notice(host: str, port: int) -> str | None:
    if not is_wildcard(host):
        return None
    lines = [f"RenFlow is listening on all network interfaces (port {port})."]
    for address in lan_ipv4_addresses():
        lines.append(f"LAN URL: http://{address}:{port}")
    lines.append(
        "WARNING: complete /setup immediately after first launch, or use "
        "--host 127.0.0.1 to restrict access to this computer."
    )
    return "\n".join(lines)
