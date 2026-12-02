# Methodology & investigation log

Full reasoning behind the toolkit, plus fallback variants for when the default path is
blocked by a stripped-down operator OOBE.

## Device under test

- **AIS Smart Soundbar**, model **ZTE ZXV10 S300A**
- Android TV 12, **Amlogic S905X4**, 2 GB RAM / 32 GB storage
- Handed out as a promo gift **without an attached subscription**
- Symptom: setup wizard stuck on `Cannot switch internet` / `Ethernet cable cannot reach
  Internet`, despite a valid DHCP lease, router visibility, and successful ping.

## Phase A — Network reconnaissance

Full TCP sweep (`tools/scan_ports.py`) returns **only**:

```
6466/tcp  Android TV Remote v2 (command, TLS)
6467/tcp  Android TV Remote v2 (pairing, TLS)
```

ADB 5555 (and the whole 5555–5585 range), HTTP/S, Cast 8008/8009, telnet, SSH, UPnP: all
closed. The TLS certificate presented on both ports is self-signed and encodes the model:

```
CN=atvremote/<MAC>, dnQualifier=AIS_SoundBar_S905X4/S300A_AIS_SMART_SOUNDBAR/AISSMARTSOUNDBAR
```

**Takeaway:** the only live network service is the Android TV Remote. No shell is exposed.

## Phase B — Android TV Remote v2

The `androidtvremote2` library implements the Google TV remote protocol:

1. Generate a client cert, connect to the **pairing** port 6467 (TLS).
2. Device shows a 6-digit code; the client proves it by hashing both certs + the code.
3. Reconnect to the **command** port 6466 with the stored cert to send key/text/app commands.

Pairing succeeds **even while the device is stuck in the wizard** — the remote service runs
at system level. After pairing, `device_info` reports e.g.
`{'manufacturer': 'ZTE', 'model': 'AISSMARTSOUNDBAR', 'sw_version': '6.1.683155326'}` and
`current_app` is `com.google.android.tungsten.setupwraith` — the **stock Google** setup
wizard, confirming the block is the standard network-validation step, not a custom launcher.

Global keys (`HOME`, `SETTINGS`, `ALL_APPS`) are suppressed inside the wizard, so you cannot
jump straight to Settings — the wizard's own flow must be driven, or the network gate passed.

## Phase C — The connectivity / activation gate

### Why it fails on the device but not the PC

From a PC on the **same LAN**, all of Android's standard probes return `204`:

```
http://connectivitycheck.gstatic.com/generate_204  -> 204
http://www.google.com/generate_204                 -> 204
http://clients3.google.com/generate_204            -> 204
```

So the network and the probe mechanism are fine. The device still fails, and changing DNS
(public **or** AIS) changes nothing. That rules out a DNS-resolution fault and points to the
firmware's **captive-portal probe URL** (`captive_portal_http_url`) being aimed at an AIS
**activation** server that only returns success for a provisioned unit.

### The bypass

Android validates a network on an **HTTP 204** from its probe. `tools/net_intercept.py`
makes the PC return that 204, and serves DNS so the probe host resolves to the PC. Point the
device's DNS at the PC and re-trigger the check.

### Getting the device to use the PC as DNS

The stripped AIS OOBE often **hides IP settings** on the saved-network screen (only
"Use Ethernet" / "Other network" remain). Three ways around it, in order of convenience:

1. **"Other network" manual add.** Re-add your own SSID via *Other network*; the manual-add
   flow usually re-exposes **Advanced options → IP settings → Static**, where you can set
   DNS to the PC.
2. **Ethernet static.** Plug in a cable; the Ethernet entry typically still offers
   **IP settings → Static** and **Proxy**, even when Wi-Fi doesn't.
3. **PC Wi-Fi hotspot (most robust).** Host a hotspot on the PC and connect the soundbar to
   it — the PC's DHCP hands itself out as gateway **and** DNS, so no device-side config is
   needed. See below.

### PC hotspot variant (Windows)

Windows "Mobile hotspot" uses ICS, which runs its **own** DNS proxy on `192.168.137.1:53`,
conflicting with the interceptor. Chain through it instead of fighting it:

1. Start Mobile hotspot (Settings → Network → Mobile hotspot), share the internet adapter.
2. Set the **PC internet adapter's** DNS to `127.0.0.1` so the ICS proxy forwards client
   queries to the interceptor.
3. Run `python tools/net_intercept.py --pc-ip 192.168.137.1 --device <device-137-ip>`.
4. Connect the soundbar to the hotspot; it gets `192.168.137.1` as gateway+DNS automatically.

On an isolated hotspot you can safely pass `--hijack-all` so **every** lookup resolves to the
PC and the 204 is unavoidable.

### Gotchas

- **VPN kills DNS.** NordVPN/NordLynx (and most WireGuard VPNs) capture port 53 — even on
  loopback. Disconnect before running the interceptor.
- **Firewall.** Allow inbound UDP/53 and TCP/80 from the LAN (see README).
- **IPv6 / HTTPS.** If the device probes over IPv6 (it may have a public v6 address) or only
  over HTTPS, an IPv4 DNS hijack can be bypassed. The hotspot variant (sole gateway, IPv6 off
  on the shared link) closes that hole.

## Phase D — Enable ADB, remove the operator dependency

Once the wizard accepts the network and you reach the launcher:

1. **About → Build** ×7 to unlock Developer options.
2. Enable **Network debugging / USB debugging (ADB)**.
3. `adb connect <device-ip>:5555` then:
   ```
   settings put global captive_portal_mode 0        # stop the check entirely
   settings get global captive_portal_http_url      # see what AIS pointed it at
   pm list packages | grep -iE "ais|provision|operator"
   pm disable-user --user 0 <ais.package>           # neutralise provisioning app(s)
   ```

With the check disabled and the provisioning package disabled, the box behaves as a generic
Android TV device.

## Pure-AUX fallback (no Android access)

If you only want the speaker: check for a physical **optical (S/PDIF)**, **AUX**, or
**HDMI-ARC** input and a **Source/Bluetooth** button. On many soundbars the amplifier reads
those inputs at the hardware level, independent of the Android boot state — so the bar can be
used as a plain speaker even while Android is locked.
