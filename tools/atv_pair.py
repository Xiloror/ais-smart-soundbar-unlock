#!/usr/bin/env python3
"""Pair with the Android TV Remote v2 service (ports 6466/6467) and dump device info.

A 6-digit code is shown on the TV; enter it when prompted. The client certificate and
key are saved next to this script and reused, so you only pair once.

Usage:
    python atv_pair.py --host 192.168.1.108
"""
import argparse
import asyncio
import os

from androidtvremote2 import (AndroidTVRemote, CannotConnect, ConnectionClosed,
                              InvalidAuth)

BASE = os.path.dirname(os.path.abspath(__file__))


async def dump(remote):
    await asyncio.sleep(2)
    print("\n========== DEVICE INFO ==========")
    print(f"device_info : {remote.device_info}")
    print(f"is_on       : {remote.is_on}")
    print(f"current_app : {remote.current_app!r}")
    print(f"volume_info : {remote.volume_info}")
    print("=================================")


async def main(host, name, certfile, keyfile):
    remote = AndroidTVRemote(client_name=name, certfile=certfile,
                             keyfile=keyfile, host=host, enable_ime=True)
    gen = await remote.async_generate_cert_if_missing()
    print(f"[*] cert generated now? {gen} ({certfile})")

    try:
        print("[*] Trying direct connect (already paired?)...")
        await remote.async_connect()
        print("[+] Already paired — connected without pairing.")
        await dump(remote)
        remote.disconnect()
        return
    except InvalidAuth:
        print("[*] Not paired yet -> starting pairing flow.")
    except (CannotConnect, ConnectionClosed, OSError, asyncio.TimeoutError) as e:
        print(f"[*] Direct connect failed ({type(e).__name__}) -> pairing flow.")

    await remote.async_start_pairing()
    print("[+] A 6-digit code should now be displayed on the TV screen.")
    code = input("    Enter the pairing code: ").strip()

    try:
        await remote.async_finish_pairing(code)
    except InvalidAuth as e:
        print(f"[!] InvalidAuth (wrong code?): {e}")
        return
    print("[+] PAIRING SUCCESS. Cert/key saved for reuse.")

    await remote.async_connect()
    print("[+] CONNECTED.")
    await dump(remote)
    remote.disconnect()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", required=True)
    ap.add_argument("--name", default="pc-unlock")
    ap.add_argument("--certfile", default=os.path.join(BASE, "atv_cert.pem"))
    ap.add_argument("--keyfile", default=os.path.join(BASE, "atv_key.pem"))
    a = ap.parse_args()
    asyncio.run(main(a.host, a.name, a.certfile, a.keyfile))
