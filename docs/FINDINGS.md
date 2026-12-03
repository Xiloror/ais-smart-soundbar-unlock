# Field findings — live investigation (ZTE ZXV10 S300A on AIS Fibre)

Concrete results captured while unlocking a real unit. These confirm the mechanism of the
operator gate and document the exact gotchas so others don't lose time on them.

## Unit & network

- Device: **ZTE ZXV10 S300A**, Android TV 12, Amlogic **S905X4**, software **6.1.683155326**.
- ATV Remote cert identity: `CN=atvremote/<MAC>, dnQualifier=AIS_SoundBar_S905X4/S300A_AIS_SMART_SOUNDBAR/AISSMARTSOUNDBAR`.
- OOBE foreground app: `com.google.android.tungsten.setupwraith` (the **stock Google** setup wizard).
- Network: **AIS Fibre (Thailand)**, CGNAT WAN (`100.95.x.x`), IPv6 `2405:9800::/…`, ZTE **TR-069-managed** router.

## Attack surface

Full TCP sweep → **only `6466` and `6467` open** (Android TV Remote v2). ADB/HTTP/Cast/telnet/SSH/UPnP all closed.

## Root cause — confirmed

The Android connectivity validation runs **two probes**, and this device requires **both**:

| Probe | Target observed | Result needed |
|---|---|---|
| HTTP  | `http://connectivitycheck.gstatic.com/generate_204` | HTTP `204` |
| HTTPS | `https://www.google.com/gen_204` | `204` over a **valid** TLS cert |

- Serving HTTP `204` **alone is not enough** — the wizard still shows "cannot reach internet".
- The **HTTPS probe validates the certificate**: a self-signed MITM `204` is rejected with
  `SSLV3_ALERT_CERTIFICATE_UNKNOWN`. So you **cannot** fake the HTTPS probe.
- On the normal AIS LAN, the device's probe resolves/connects but the HTTPS check never
  succeeds → the operator **activation gate**. Changing the device's DNS (public or AIS) does
  not help, because the gate is not a DNS-resolution failure.
- Other OOBE traffic seen: **NTP** (`time.android.com`, `th.pool.ntp.org`) and **DNS-over-TLS**
  (port `853`) to the gateway.
- **AIS provisioning/activation server observed: `stbatv1.myaisfibre.com`** (`stb` = set-top-box).

Because the HTTPS probe must really succeed, the only way through is to give the device a
**genuinely working, non-blocked path to Google** — i.e. route it through a machine AIS does
not gate (a PC via NAT). Faking the check locally is a dead end on this firmware.

## The working bypass (in principle) + the gotchas that bite

Route the soundbar through a PC (Windows Mobile Hotspot / ICS NAT) so its WAN egresses as the
PC. Confirmed sub-steps and traps:

1. **Router DHCP "DNS server" override** to the PC's IP *works* and applies **without a reboot**
   (the device picks up the new DNS on its next lease / check). This is the clean way to point
   the device at a PC-side responder while it stays on the house WiFi.
2. **5 GHz had AP/client isolation** → the device on 5 GHz could not reach the PC at all.
   Use **2.4 GHz** (or disable isolation).
3. The **stripped AIS OOBE hides "IP settings / Advanced"** on saved networks (only
   "Use Ethernet" / "Other network" remain), so device-side static DNS is often unavailable.
4. While an **ATV Remote with IME is connected, on-screen text entry is hijacked** — the SSID/
   password fields won't accept typing. Disconnect the remote (or pair with `enable_ime=False`)
   before the user types on the device.
5. **Windows Mobile Hotspot** quirks: it **auto-switches off** (disable via
   `HKLM\SYSTEM\CurrentControlSet\Services\icssvc\Settings\PeerlessTimeoutEnabled = 0`), the
   **band** must match the device, and re-association can be flaky (a device reboot forces a
   clean scan + fresh connectivity check).
6. **⚠️ The big one — VPN "Threat Protection" breaks the NAT.** With **NordVPN** installed, even
   when "disconnected", the `nordsec-threatprotection-service` (and friends) keep **WFP filters**
   active that **drop forwarded/NAT'd traffic from other devices**. Symptom in a capture: the
   soundbar **sends** packets to Google (`142.251.x:80/443`, `172.253.x:5228`) but receives
   **zero replies** (only local DHCP comes back). The PC's own traffic works, masking the issue.
   **Fully quit the VPN app and disable Threat Protection / Kill Switch** before relying on ICS NAT.

## How to verify the NAT with a capture (built-in, no extra tools)

`pktmon` (Administrator), filtered to the device's hotspot IP, gives tcpdump-style output:

```
pktmon filter remove
pktmon filter add ATV -i <device-hotspot-ip>
pktmon start --capture --pkt-size 0 --file-name cap.etl
#   ... let the device re-run its check ...
pktmon stop
pktmon format cap.etl -o cap.txt
```

Then check **inbound** lines (`<internet-ip> > <device-ip>`): if you only ever see outbound to
the internet and **no replies**, the NAT/forwarding is being blocked (see gotcha #6).

## DEFINITIVE: no network trick can pass this gate

The decisive test. We put the soundbar on an **iPhone Personal Hotspot** — genuine 4G internet,
working carrier-grade NAT, honest (non-AIS) DNS: *exactly* what a correctly-NAT'd PC hotspot
would provide. **The soundbar still showed "cannot reach internet".**

That rules out every network-level cause at once:
- Not DNS poisoning — the iPhone used honest DNS, not AIS's.
- Not a per-device block on the AIS fixed line — the iPhone is a different network (cellular).
- Not a NAT/connectivity problem — the iPhone's NAT works perfectly.

Conclusion: the "connectivity check" is really an **activation check**, hardwired in the firmware
to an AIS endpoint (`stbatv1.myaisfibre.com`) that is a **public domain reachable from any
network**. The device identifies itself (serial / MAC / client cert) and the server answers
"not provisioned", so the OOBE blocks **regardless of the network**. It is a device-identity
lock, not a reachability problem.

### Why the PC Wi-Fi hotspot ("UNLOCK") was dropped

On the test machine ICS **forwarded** the soundbar's packets but never **translated** the source
address (no NAT masquerade), so replies from the internet had nowhere to return and the device
saw no internet. Causes stacked up: NordVPN's kernel **Divert Driver** (survives stopping the
service; needs uninstall + reboot), then **HNS/WSL2** also contends for the NAT role; `New-NetNat`
(WinNAT) refuses to run alongside ICS, and the Realtek adapter reports *Hosted network: No*, so
there is no AP without ICS. All of that is now **moot**: even a *perfect* NAT (the iPhone) does
not pass the gate, so repairing ICS would only reproduce the iPhone's failure.

## OOBE foothold via the Android TV Remote — and its ceiling

A genuinely useful crack, though it does not reach far enough on its own:

- `send_launch_app_command("market://details?id=…")` **launches the Play Store on top of the
  locked setup wizard** — the OOBE does resolve `VIEW`/app-link intents. `current_app` flips from
  `com.google.android.tungsten.setupwraith` to `com.android.vending`, confirmed over the wire.
- But it dead-ends: the Play Store is **gated behind sign-in** (the "Sign in" button is inert in
  OOBE, so no app pages, no "Open" buttons, no installs), `intent:#Intent;…;end` URIs are
  **rejected** by the device, and `HOME` / `MENU` / `APP_SWITCH` / `ASSIST` / `BACK` do **not**
  escape to the launcher (`BACK` returns into the wizard). `https://` opens nothing (no browser).

So the remote can put an app in front of the wizard, but cannot reach **Settings** (needed for
Developer options → ADB), because Settings has no store listing and the only launch path that
works is app-links to published, installed apps behind a dead sign-in. Dead end for enabling ADB.

Physical audio inputs (AUX/optical) produce **no sound** while the OOBE is unfinished — the unit
is unusable even as a dumb speaker until setup completes.

## What is left: the hardware / firmware route (Amlogic S905X4)

The lock lives in the firmware, so it must be removed from below the OS:

- **UART serial console** (gentlest first step): a 3.3 V USB–TTL adapter (CP2102/CH340) on the
  board's TX/RX/GND pads. Many Amlogic boxes drop to a **password-less u-boot (or root) console**;
  from there enable `adbd` / adjust bootargs, then run
  `settings put global device_provisioned 1`, `settings put secure user_setup_complete 1`, and
  `pm disable-user --user 0 <ais.activation.package>` to skip the OOBE and neutralise AIS.
- **USB Burning Mode** (heavier): the Amlogic USB Burning Tool over a USB-A↔A cable (device in
  burn mode) to dump and reflash a patched image. The external USB-A port is host-only, so this
  likely needs the internal OTG test points.
- Always **dump before writing** (anti-brick).

### Goal once a shell exists
```
settings put global device_provisioned 1
settings put secure user_setup_complete 1
pm list packages | grep -iE "ais|provision|activat"
pm disable-user --user 0 <ais.activation.package>
```
