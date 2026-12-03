#!/usr/bin/env python3
"""Fast threaded TCP port sweep for a single host (cross-platform, stdlib only).

On a locked AIS Smart Soundbar you should typically see ONLY 6466 and 6467 open
(Android TV Remote v2). Everything else — ADB 5555, HTTP, Cast 8008/8009 — is closed.

Usage:
    python scan_ports.py 192.168.1.108
    python scan_ports.py 192.168.1.108 --ports 1-10000 --timeout 0.4 --workers 200
"""
import argparse
import socket
from concurrent.futures import ThreadPoolExecutor


def parse_ports(spec: str):
    ports = set()
    for part in spec.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            ports.update(range(int(a), int(b) + 1))
        elif part:
            ports.add(int(part))
    return sorted(p for p in ports if 0 < p < 65536)


def check(host, port, timeout):
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        return port if s.connect_ex((host, port)) == 0 else None
    except OSError:
        return None
    finally:
        s.close()


def main():
    ap = argparse.ArgumentParser(description="Threaded TCP port scanner.")
    ap.add_argument("host")
    ap.add_argument("--ports", default="1-10000,49152-49170,5555-5585",
                    help="comma list / ranges (default covers common + UPnP + ADB range)")
    ap.add_argument("--timeout", type=float, default=0.4)
    ap.add_argument("--workers", type=int, default=200)
    args = ap.parse_args()

    ports = parse_ports(args.ports)
    print(f"[*] Scanning {args.host}: {len(ports)} ports, timeout={args.timeout}s, workers={args.workers}")
    open_ports = []
    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        for res in ex.map(lambda p: check(args.host, p, args.timeout), ports):
            if res:
                open_ports.append(res)
    open_ports.sort()
    print(f"\n[+] OPEN TCP PORTS on {args.host}:")
    if not open_ports:
        print("    (none found)")
    for p in open_ports:
        hint = {6466: "Android TV Remote v2 (command, TLS)",
                6467: "Android TV Remote v2 (pairing, TLS)",
                5555: "ADB", 8008: "Cast", 8009: "Cast (TLS)"}.get(p, "")
        print(f"    {p:<6} {hint}")


if __name__ == "__main__":
    main()
