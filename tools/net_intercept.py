#!/usr/bin/env python3
"""Local connectivity-check interceptor: fake DNS + HTTP 204 responder.

Android marks a network "validated" when its captive-portal probe returns HTTP 204.
This tool makes YOUR PC answer that probe for your own device:

  * DNS server (UDP :53): logs every query; for the known probe hostnames it answers
    with the PC's IP; everything else is forwarded to a real upstream resolver so the
    device keeps working normally.
  * HTTP server (:80): answers 204 to any request (logs host/path/UA).

Point the device's DNS at this PC (device static DNS, or a PC hotspot's DHCP), then
re-trigger its connectivity check. The log shows the exact probe host (confirming the
operator gate) and the 204 that unblocks it.

Requires the PC firewall to allow inbound UDP/53 and TCP/80 from the LAN, and no VPN
hijacking DNS (disconnect NordVPN/WireGuard first). Binding :53/:80 may need admin on
some systems.

Usage:
    python net_intercept.py --pc-ip 192.168.1.102 --device 192.168.1.108
    python net_intercept.py --pc-ip 192.168.137.1 --device 192.168.137.2 --hijack-all
"""
import argparse
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from dnslib import QTYPE, RCODE, RR, A, DNSRecord

# Default Android / Google connectivity-probe hostnames (stock setupwraith uses these).
DEFAULT_HIJACK = [
    "connectivitycheck.gstatic.com",
    "connectivitycheck.android.com",
    "clients3.google.com",
    "clients1.google.com",
    "www.gstatic.com",
    "play.googleapis.com",
]

CFG = {}


def ts():
    return time.strftime("%H:%M:%S")


def log(tag, *a):
    print(f"[{ts()}] [{tag}]", *a, flush=True)


class H(BaseHTTPRequestHandler):
    def _handle(self):
        src = self.client_address[0]
        tag = "HTTP*" if src == CFG["device"] else "HTTP"
        log(tag, f"{self.command} http://{self.headers.get('Host','?')}{self.path} "
                 f"from {src} UA={self.headers.get('User-Agent','?')}")
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self.end_headers()

    do_GET = do_HEAD = do_POST = _handle

    def log_message(self, *a):
        pass


def run_http():
    ThreadingHTTPServer(("0.0.0.0", 80), H).serve_forever()


def forward(data, upstream):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(4)
    try:
        s.sendto(data, (upstream, 53))
        return s.recvfrom(4096)[0]
    finally:
        s.close()


def run_dns():
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("0.0.0.0", 53))
    log("INIT", f"DNS :53 up — hijack->{CFG['pc_ip']} for {sorted(CFG['hijack']) if not CFG['hijack_all'] else 'ALL hosts'}")
    while True:
        try:
            data, addr = sock.recvfrom(4096)
            src = addr[0]
            try:
                req = DNSRecord.parse(data)
                qname = str(req.q.qname).rstrip(".").lower()
                qtype = QTYPE[req.q.qtype]
            except Exception as e:
                log("DNS", f"parse error from {src}: {e}")
                continue
            tag = "DNS*" if src == CFG["device"] else "DNS"
            hijack = CFG["hijack_all"] or qname in CFG["hijack"]
            log(tag, f"{qtype:5} {qname} from {src} -> {'HIJACK' if hijack else 'forward'}")
            if hijack:
                reply = req.reply()
                if qtype == "A":
                    reply.add_answer(RR(req.q.qname, QTYPE.A, rdata=A(CFG["pc_ip"]), ttl=30))
                else:
                    reply.header.rcode = RCODE.NOERROR  # empty AAAA -> device falls back to A
                sock.sendto(reply.pack(), addr)
            else:
                try:
                    sock.sendto(forward(data, CFG["upstream"]), addr)
                except Exception as e:
                    log("DNS", f"upstream fail for {qname}: {e}")
        except Exception as e:
            log("DNS", f"loop error: {e}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pc-ip", required=True, help="PC IP the device should reach (the DNS/204 target)")
    ap.add_argument("--device", default="", help="device IP (only to tag its lines with *)")
    ap.add_argument("--upstream", default="1.1.1.1", help="real upstream resolver for non-hijacked queries")
    ap.add_argument("--hijack", nargs="*", default=DEFAULT_HIJACK, help="hostnames to hijack to --pc-ip")
    ap.add_argument("--hijack-all", action="store_true", help="hijack EVERY A query to --pc-ip (use on an isolated hotspot)")
    a = ap.parse_args()
    CFG.update(pc_ip=a.pc_ip, device=a.device, upstream=a.upstream,
               hijack=set(h.lower() for h in a.hijack), hijack_all=a.hijack_all)

    threading.Thread(target=run_http, daemon=True).start()
    log("INIT", "HTTP :80 up (returns 204)")
    try:
        run_dns()
    except PermissionError as e:
        log("FATAL", f"bind failed (admin/firewall): {e}")
    except OSError as e:
        log("FATAL", f"bind failed (port in use? VPN? ICS on :53?): {e}")


if __name__ == "__main__":
    main()
