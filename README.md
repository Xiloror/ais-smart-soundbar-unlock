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

Conclusion: the firmware's **captive‑portal / activation probe** is pointed at a server that
only returns success for a **provisioned** (subscribed) unit. No real network fault — an
**operator activation lock**.

> ⚠️ **Proven: no network trick passes this gate.** We tested the soundbar on an **iPhone
> Personal Hotspot** (real 4G, working NAT, honest DNS) and it *still* reported "cannot reach
> internet". The check is an **activation check** hardwired to a public AIS endpoint
> (`stbatv1.myaisfibre.com`) that rejects the device by identity, on **any** network. Serving a
> local HTTP `204` is **not** enough (the HTTPS probe also runs and validates a real cert), and
> changing DNS or routing through a PC NAT changes nothing. See
> [`docs/FINDINGS.md`](docs/FINDINGS.md) for the full evidence and the remaining
> **hardware/UART route** (Amlogic S905X4) that actually removes the lock.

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

### Phase C — Connectivity/activation gate (historical attempt — does NOT work on S300A)

> ⚠️ **This phase is kept for the record; on the AIS S300A it does not get you through.** The
> local `204` responder works but the device also runs an **HTTPS** probe (rejects a self‑signed
> MITM: `SSLV3_ALERT_CERTIFICATE_UNKNOWN`) and ultimately an **activation check** that fails on
> any network (proven with an iPhone 4G hotspot). Skip to the hardware route in
> [`docs/FINDINGS.md`](docs/FINDINGS.md). The steps below remain useful only to *log* the probe
> host and confirm the gate.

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

> The device probes over **HTTPS** with real cert validation and runs an **activation** check,
> so this does not pass. The PC Wi‑Fi hotspot variant (PC as sole gateway via NAT) was also
> tried and fails for the same reason — see [`docs/FINDINGS.md`](docs/FINDINGS.md).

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
| Recon / attack‑surface mapping | ✅ verified (only 6466/6467 open) |
| ATV Remote pairing + full key/text control | ✅ verified |
| Local DNS hijack + `204` responder | ✅ works, but ❌ insufficient (HTTPS probe + activation check) |
| Network‑level gate bypass (DNS / PC NAT / iPhone 4G) | ❌ **proven impossible** — device‑identity activation lock |
| OOBE foothold via ATV Remote (`market://` → Play Store) | ✅ cracks OOBE, ❌ sign‑in‑gated, can't reach Settings |
| ADB enable + AIS removal | ⛔ requires hardware route (UART / USB Burning) |

Reports from other S300A owners welcome — especially anyone who reaches a **UART / u‑boot**
console: open an issue with the pad locations and boot log so we can map a repeatable unlock.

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
