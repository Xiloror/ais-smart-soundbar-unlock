#!/usr/bin/env python3
"""Interactive Android TV Remote control (after pairing with atv_pair.py).

Reads commands from stdin and sends them live. Foreground-app / volume / power
changes are printed as they happen, giving feedback while you navigate a UI you
cannot otherwise inspect.

Commands:
    <KEYCODE>      e.g. DPAD_DOWN, DPAD_CENTER, BACK, HOME, KEYCODE_ENTER
    TEXT:<string>  inject text (e.g. a Wi-Fi SSID)
    APP:<id|link>  launch an app / deep link
    REPEAT:n:KEY   send KEY n times
    INFO           print device_info / power / app / volume
    QUIT           disconnect and exit

Usage:
    python atv_control.py --host 192.168.1.108
"""
import argparse
import asyncio
import os
import sys

from androidtvremote2 import AndroidTVRemote, ConnectionClosed

BASE = os.path.dirname(os.path.abspath(__file__))


async def main(host, name, certfile, keyfile):
    remote = AndroidTVRemote(client_name=name, certfile=certfile,
                             keyfile=keyfile, host=host, enable_ime=True)
    await remote.async_generate_cert_if_missing()
    await remote.async_connect()
    remote.add_is_on_updated_callback(lambda v: print(f"  [event] is_on -> {v}"))
    remote.add_current_app_updated_callback(lambda v: print(f"  [event] current_app -> {v!r}"))
    remote.add_volume_info_updated_callback(lambda v: print(f"  [event] volume -> {v}"))
    remote.keep_reconnecting()
    print(f"[+] Connected. device_info={remote.device_info}")
    print("    Type commands (QUIT to exit). See --help for the command list.")

    loop = asyncio.get_event_loop()
    while True:
        line = await loop.run_in_executor(None, sys.stdin.readline)
        if not line:
            break
        raw = line.strip()
        if not raw:
            continue
        try:
            if raw == "QUIT":
                break
            elif raw == "INFO":
                print(f"  device_info={remote.device_info} is_on={remote.is_on} "
                      f"app={remote.current_app!r} vol={remote.volume_info}")
            elif raw.startswith("TEXT:"):
                remote.send_text(raw[5:]); print(f"  sent text {raw[5:]!r}")
            elif raw.startswith("APP:"):
                remote.send_launch_app_command(raw[4:]); print(f"  launched {raw[4:]!r}")
            elif raw.startswith("REPEAT:"):
                _, n, k = raw.split(":", 2)
                for _ in range(int(n)):
                    remote.send_key_command(k); await asyncio.sleep(0.25)
                print(f"  sent {n}x {k}")
            else:
                remote.send_key_command(raw); print(f"  sent key {raw}")
        except ConnectionClosed as e:
            print(f"  [connection closed] {e}")
        except Exception as e:
            print(f"  [error] {type(e).__name__}: {e}")
    remote.disconnect()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", required=True)
    ap.add_argument("--name", default="pc-unlock")
    ap.add_argument("--certfile", default=os.path.join(BASE, "atv_cert.pem"))
    ap.add_argument("--keyfile", default=os.path.join(BASE, "atv_key.pem"))
    a = ap.parse_args()
    asyncio.run(main(a.host, a.name, a.certfile, a.keyfile))
