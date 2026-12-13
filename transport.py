"""One framed SSC connection over an existing private Tailscale network."""
import hmac
import ipaddress
import json
import os
import secrets
import re
import shutil
import socket
import struct
import subprocess

PORT = 47692
TAILNET = ipaddress.ip_network("100.64.0.0/10")
HEADER = struct.Struct("!cI")
LIMITS = {b"T": 64, b"Y": 0, b"N": 0, b"X": 0, b"J": 1_000_000,
          b"P": 0, b"Q": 8, b"R": 8, b"C": 4096, b"A": 640, b"I": 256, b"V": 256_000, b"O": 4096, b"D": 64,
          b"B": 16384, b"E": 0, b"F": 1}


def tailnet_ip(value):
    addr = ipaddress.IPv4Address(value.strip())
    if addr not in TAILNET:
        raise ValueError("Enter the laptop's Tailscale IPv4 address.")
    return str(addr)


def tailscale_exe():
    exe = shutil.which("tailscale")
    if not exe and os.name == "nt":
        exe = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"),
                           "Tailscale", "tailscale.exe")
    return exe or "tailscale"


def local_ip():
    return tailnet_ip(subprocess.check_output([tailscale_exe(), "ip", "-4"],
                                             text=True, timeout=5).splitlines()[0])


def verify_peer(value):
    address = tailnet_ip(value)
    status = json.loads(subprocess.check_output(
        [tailscale_exe(), "status", "--json"], text=True, timeout=4))
    peers = (status.get("Peer") or {}).values()
    if not any(address in (peer.get("TailscaleIPs") or []) for peer in peers):
        raise ValueError("The other laptop is not visible in your Tailscale network.")
    return address


def new_code():
    return f"{secrets.randbelow(10**10):010d}"


def normalize_code(value):
    code = value.strip().lower()
    if not re.fullmatch(r"[a-z0-9]{10,32}", code):
        raise ValueError("Use a key of 10–32 lowercase letters or digits.")
    return code


def pack(kind, data=b""):
    if kind not in LIMITS or len(data) > LIMITS[kind]:
        raise ValueError("Invalid packet.")
    return HEADER.pack(kind, len(data)) + data


def read_exact(conn, size):
    data = bytearray()
    while len(data) < size:
        part = conn.recv(size - len(data))
        if not part:
            raise EOFError("Peer disconnected.")
        data.extend(part)
    return bytes(data)


def receive(conn):
    kind, size = HEADER.unpack(read_exact(conn, HEADER.size))
    if kind not in LIMITS or size > LIMITS[kind]:
        raise ValueError("Invalid packet.")
    return kind, read_exact(conn, size)


def host_handshake(conn, code, request_approval):
    conn.settimeout(5)
    kind, supplied = receive(conn)
    if kind != b"T" or not hmac.compare_digest(supplied, normalize_code(code).encode("ascii")):
        conn.sendall(pack(b"N"))
        return False
    accepted = request_approval()
    conn.sendall(pack(b"Y" if accepted else b"N"))
    return accepted


def client_handshake(conn, code):
    conn.settimeout(50)
    conn.sendall(pack(b"T", code.encode("ascii")))
    return receive(conn)[0] == b"Y"


def connect(source, peer):
    return socket.create_connection((verify_peer(peer), PORT), timeout=5,
                                    source_address=(tailnet_ip(source), 0))
