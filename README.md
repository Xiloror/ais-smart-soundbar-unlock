# AIS Smart Soundbar Unlock — ZTE ZXV10 S300A (Amlogic S905X4)

Toolkit and method to regain control of an **AIS Smart Soundbar** (`ZTE ZXV10 S300A`,
Android TV 12, Amlogic S905X4) that is **stuck in the Android TV setup wizard** with
`Cannot switch internet` / `Ethernet cable cannot reach Internet`, even though the device
has a valid IP, appears in the router, and answers ping.

This happens on units handed out as **promo gifts without an attached subscription**: the
operator firmware gates the setup behind an **activation / connectivity check** that never
succeeds, so the device can never finish onboarding and is effectively bricked for the owner.

> ⚠️ **Ownership & scope.** This is a right‑to‑repair toolkit for a device **you own**, on
> **your own LAN**. It does **not** attack, brute‑force, or even contact AIS/operator
> infrastructure. The entire method runs locally: a port scan of your own device, the
> standard Android TV Remote protocol, and a local DNS/HTTP responder on your own PC that
> answers your own device's connectivity probe. Use it only on hardware you are authorised
> to modify.

---

## What's going on (root‑cause analysis)

| Observation | Meaning |
|---|---|
| Device has DHCP IP, pings, visible on router | Link/L3 is fine |
| From a PC on the **same LAN**, Google's `generate_204` returns **204** | The internet path works |
| The soundbar still reports "no internet" | The device‑side check is failing, not the network |
| Changing DNS (public **or** AIS) changes nothing | Not a DNS‑resolution problem |
| Foreground app is `com.google.android.tungsten.setupwraith` | Stuck in the **stock Google** setup wizard, network step |

Conclusion: the firmware's **captive‑portal / activation probe** (`captive_portal_http_url`)
is pointed at a server that only returns success for a **provisioned** (subscribed) unit.
No real network fault — an **operator activation lock**.

**The bypass:** Android marks a network "validated" when its captive‑portal probe gets an
**HTTP `204`**. We make the PC answer that probe ourselves (become the device's DNS + a
`204` endpoint). The wizard then believes it has internet and moves on, after which ADB can
be enabled and the operator dependency removed.

---

## Attack surface (what's actually reachable)

A full TCP sweep of the device typically shows **only two open ports**:

```
6466/tcp  Android TV Remote v2 — command channel (TLS)
6467/tcp  Android TV Remote v2 — pairing channel (TLS)
```

Everything else — ADB (5555), HTTP, Cast (8008/8009), telnet, SSH, UPnP — is closed.
The TLS certificate on 6466/6467 identifies the unit, e.g.:

```
CN=atvremote/<MAC>, dnQualifier=AIS_SoundBar_S905X4/S300A_AIS_SMART_SOUNDBAR/AISSMARTSOUNDBAR
```

So the only live foothold is the **Android TV Remote**, which gives full D‑pad / key / text
control of the UI — enough to drive the wizard and, later, enable developer options.

---

## Requirements

- A Windows / Linux / macOS PC **on the same LAN** as the soundbar.
- Python 3.10+ and `pip`.
- `adb` (Android platform‑tools) for the final steps.
- The soundbar's **HDMI output on a screen you can see** (for the one‑time pairing code),
  and its **physical remote** (optional but handy).
- Install deps:

```bash
pip install -r requirements.txt
```

> **VPN warning:** A running VPN (e.g. NordVPN/NordLynx) will hijack DNS port 53 and break
> the interceptor — **disconnect it first**.

---

## Method

### Phase A — Recon (confirm the foothold)

```bash
python tools/scan_ports.py 192.168.1.108
```

Expect only `6466` and `6467` open. (Optional: inspect the TLS cert to confirm the model.)

### Phase B — Pair & control the Android TV Remote

```bash
python tools/atv_pair.py --host 192.168.1.108
```

A 6‑digit code appears on the TV; type it in. The client cert/key are saved locally
(`atv_cert.pem` / `atv_key.pem`, git‑ignored) and reused — **no re‑pairing** afterward.
Then drive the device:

```bash
python tools/atv_control.py --host 192.168.1.108
# interactive: DPAD_DOWN, DPAD_CENTER, BACK, TEXT:mytext, APP:<id>, INFO, QUIT
```

`INFO` prints `device_info` (manufacturer/model/sw_version), power state, foreground app and
volume — useful live feedback while navigating.

### Phase C — Defeat the connectivity/activation gate

1. Start the interceptor on the PC (becomes a fake DNS + `204` responder):

   ```bash
   python tools/net_intercept.py --pc-ip 192.168.1.102 --device 192.168.1.108
   ```

2. Allow the LAN through the PC firewall (Windows, **elevated** shell):

   ```powershell
   New-NetFirewallRule -DisplayName "ATV-DNS"  -Direction Inbound -Protocol UDP -LocalPort 53 -RemoteAddress 192.168.1.0/24 -Action Allow
   New-NetFirewallRule -DisplayName "ATV-HTTP" -Direction Inbound -Protocol TCP -LocalPort 80 -RemoteAddress 192.168.1.0/24 -Action Allow
   ```

3. On the soundbar's Wi‑Fi, set **Static IP** and point **DNS at the PC**:

   | Field | Value |
   |---|---|
   | IP address | `192.168.1.108` |
   | Gateway | `192.168.1.1` |
   | Prefix length | `24` |
   | DNS 1 / DNS 2 | `192.168.1.102` (the PC) |

4. Reconnect to re‑trigger the check. The interceptor logs the exact probe host (confirming
   the gate) and returns `204`. The wizard should accept the network and continue.

> If the device probes over **IPv6** or **HTTPS** and still fails, use the **PC Wi‑Fi
> hotspot** variant (PC becomes the sole gateway) — see `docs/METHODOLOGY.md`.

### Phase D — Enable ADB and remove the AIS dependency

Once past the wizard you reach the launcher. Then:

1. **Settings → Device Preferences → About → Build** → click 7× to unlock **Developer options**.
2. Developer options → enable **Network debugging / USB debugging (ADB)**.
3. From the PC:

   ```bash
   adb connect 192.168.1.108:5555
   adb shell
   # Disable the captive/activation check permanently:
   settings put global captive_portal_mode 0
   # (optional) inspect what AIS set:
   settings get global captive_portal_http_url
   settings get global captive_portal_https_url
   # Identify & neutralise operator provisioning packages:
   pm list packages | grep -iE "ais|provision|setupwraith|operator"
   pm disable-user --user 0 <ais.package.name>
   ```

This leaves you with a generic Android TV box, free of the operator gate.

---

## Status

| Step | State |
|---|---|
| Recon / attack‑surface mapping | ✅ verified |
| ATV Remote pairing + full key/text control | ✅ verified |
| Local DNS hijack + `204` responder | ✅ verified (PC side) |
| OOBE connectivity gate bypass on device | 🔄 applying / collecting confirmations |
| ADB enable + AIS removal | 🔄 downstream of Phase C |

Reports from other S300A owners welcome — open an issue with your probe‑host log from
Phase C so we can map AIS's exact check endpoint.

---

## Tools

| File | Purpose |
|---|---|
| `tools/scan_ports.py` | Fast threaded TCP port sweep of the device |
| `tools/atv_pair.py` | Pair with the Android TV Remote v2 service |
| `tools/atv_control.py` | Interactive key/text/app remote control |
| `tools/net_intercept.py` | Fake DNS (selective hijack) + HTTP `204` responder |
| `docs/METHODOLOGY.md` | Full investigation log and variants |
| `docs/FINDINGS.md` | Field results from a real unit: confirmed gate mechanism, the AIS activation host, and the gotchas (incl. VPN Threat Protection breaking NAT) |

## License

MIT — see [LICENSE](LICENSE). Provided as‑is, for lawful use on devices you own.
