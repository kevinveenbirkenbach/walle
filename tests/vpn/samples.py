from __future__ import annotations

import base64
import secrets

SERVER = "server.example.org"


def key() -> str:
    """
    Returns:
        A freshly made WireGuard key.
    """
    raw = bytearray(secrets.token_bytes(32))
    raw[0] &= 248
    raw[31] = (raw[31] & 127) | 64
    return base64.b64encode(bytes(raw)).decode()


def airvpn(private: str, public: str, preshared: str) -> str:
    """Args:
        private: key of the box.
        public: key of the server.
        preshared: extra key both sides share.

    Returns:
        A file as AirVPN's generator writes it.
    """
    return (
        "[Interface]\n"
        "Address = 10.139.7.21/32,fd7d:76ee:e68f:a993:1:2:3:4/128\n"
        f"PrivateKey = {private}\n"
        "MTU = 1320\n"
        "DNS = 10.128.0.1, fd7d:76ee:e68f:a993::1\n"
        "\n"
        "[Peer]\n"
        f"PublicKey = {public}\n"
        f"PresharedKey = {preshared}\n"
        f"Endpoint = {SERVER}:1637\n"
        "AllowedIPs = 0.0.0.0/0,::/0\n"
        "PersistentKeepalive = 15\n"
    )


def mullvad(private: str, public: str) -> str:
    """Args:
        private: key of the box.
        public: key of the server.

    Returns:
        A file as Mullvad's generator writes it.
    """
    return (
        "[Interface]\n"
        "# Device: Quiet Otter\n"
        f"PrivateKey = {private}\n"
        "Address = 10.66.12.34/32,fc00:bbbb:bbbb:bb01::3:c21/128\n"
        "DNS = 10.64.0.1\n"
        "\n"
        "[Peer]\n"
        f"PublicKey = {public}\n"
        "AllowedIPs = 0.0.0.0/0,::0/0\n"
        "Endpoint = 198.51.100.7:51820\n"
    )


def proton(private: str, public: str) -> str:
    """Args:
        private: key of the box.
        public: key of the server.

    Returns:
        A file as Proton's generator writes it, with Windows line ends.
    """
    lines = (
        "[Interface]",
        "# Key for box",
        "# Bouncing = 3",
        "# NetShield = 1",
        "# Moderate NAT = off",
        "# NAT-PMP (Port Forwarding) = off",
        "# VPN Accelerator = on",
        f"PrivateKey = {private}",
        "Address = 10.2.0.2/32",
        "DNS = 10.2.0.1",
        "",
        "[Peer]",
        "# DE#1",
        f"PublicKey = {public}",
        "AllowedIPs = 0.0.0.0/0, ::/0",
        "Endpoint = 203.0.113.9:51820",
        "",
    )
    return "\r\n".join(lines)
