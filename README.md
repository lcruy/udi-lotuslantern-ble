# udi-lotuslantern-ble — Lotus Lantern plugin for eisy (eisy-ui / PG3x)

Version 0.1.1

Control **BLEDOM / ELK-BLEDOM** Bluetooth LED strips — the ones set up with the
**Lotus Lantern** phone app — from an eisy or Polisy: on/off, dimming, RGB
colour, colour presets, white temperature, all 29 firmware effects and effect
speed, usable in IoX programs and scenes.

Frame layouts come from [lotus-led-python](https://github.com/AlexMelanFromRingo/lotus-led-python)
(MIT); its `protocol.py` is vendored unchanged in `lotus_led/`.

## How it fits together

Two ways to reach the strips — pick one with the `transport` parameter:

```
 transport=native (default on eisy)
 ┌───────────────────────────────┐   BLE (ATT write to FFF3)   ┌────────────┐
 │ eisy: node server             │ ──────────────────────────► │ ELK-BLEDOM │
 │  + FreeBSD kernel BT stack    │                             └────────────┘
 └───────────────────────────────┘

 transport=bridge (strips out of the eisy's range)
 ┌──────────────┐  HTTP/LAN  ┌──────────────────────────┐  BLE  ┌────────────┐
 │ eisy         │ ─────────► │ Raspberry Pi:            │ ────► │ ELK-BLEDOM │
 │ node server  │            │ bridge/lotus_bridge.py   │       └────────────┘
 └──────────────┘            └──────────────────────────┘
```

**Native (eisy Bluetooth).** `bleak`, the library lotus-led-python is built
on, has no FreeBSD backend, but FreeBSD's own Bluetooth stack already does LE
scanning (`hccontrol le_scan`) and LE connections on the ATT channel through
L2CAP sockets. `transports/freebsd_ble.py` adds the one missing piece: a tiny
GATT client that finds the strip's FFF3 characteristic and writes frames to
it. No extra hardware, no extra packages.

> **Status:** written against the FreeBSD source and tested against a
> simulated strip, but not yet on a real eisy. Run the probe below first.

**Bridge.** A small, generic HTTP-to-BLE relay for a Raspberry Pi (or any
Linux / Windows / macOS machine) placed near strips that are out of the
eisy's radio range. It knows nothing about LED strips beyond a scan filter.

If you run PG3 on Linux with Bluetooth instead of an eisy, set
`transport=local`.

## 0. Test the eisy's Bluetooth first

SSH into the eisy, copy this folder there, close the Lotus Lantern phone app,
then:

```bash
cd udi-lotuslantern-ble
sudo python3 tools/eisy_ble_probe.py                          # adapter info + LE scan
sudo python3 tools/eisy_ble_probe.py --mac BE:60:65:xx:xx:xx --blink
```

`--blink` cycles the strip red, green, blue, then off. If it ends with
**SUCCESS**, use `transport=native` and the `addr_type` it reports. If not,
send the output back — or use the bridge.

If the adapter isn't found, check `ngctl list` for the HCI node name
(normally `ubt0hci`; set `hci_node` if it differs). If no `ubt0hci` node is
listed, **reboot the eisy**. Do not run `service bluetooth restart`: the eisy
sets Bluetooth up its own way at boot, and FreeBSD's standard script fails on
it and removes the stack.

If a connection attempt ever gets stuck ("Command disallowed" from
`hccontrol le_connect`), clear it with
`sudo python3 tools/eisy_ble_probe.py --cancel`.

### One-time privilege setup

Plugins run as a normal user, not root (`admin` under PG3; eisy-ui may use
another), but switching LE on (needed after every reboot), scanning and
cancelling a stuck connection attempt all need root. Once the plugin is
installed **and running**, run this once from the plugin's folder:

```bash
sudo sh tools/install_privileges.sh          # finds the user the plugin runs as
sudo sh tools/install_privileges.sh --check  # shows that user and the installed rule
```

It installs a sudo rule letting that user run exactly two root-owned programs
without a password: `/usr/sbin/hccontrol` and
`/usr/local/libexec/lotuslantern-hci-cancel` (a copy of `tools/hci_cancel.py`).
Nothing in the node server's own folder runs as root.
`--remove` undoes it.

**Range:** about 30 ft indoors from the eisy's internal adapter, measured on
a real eisy. Use the bridge (or a USB adapter on an extension cable, set via
`hci_node`) for strips further away.

## 1. (Optional) Set up the bridge (Raspberry Pi example)

Any Pi with built-in Bluetooth (3B+, 4, 5, Zero 2 W) running Raspberry Pi OS:

```bash
mkdir -p ~/lotus-bridge && cd ~/lotus-bridge
# copy bridge/lotus_bridge.py here, then:
python3 -m venv venv
venv/bin/pip install bleak
venv/bin/python lotus_bridge.py --port 8765 --token change-me -v
```

Check it from another machine:

```bash
curl -H 'X-Bridge-Token: change-me' 'http://PI-IP:8765/scan?timeout=8'
```

To run it at boot, edit and install `bridge/lotus-bridge.service` (instructions
at the top of the file).

Options: `--idle 60` disconnects a strip after 60 idle seconds so the phone
app can still connect (0 keeps the link open — fastest, but locks the app
out). `--token` / `LOTUS_BRIDGE_TOKEN` requires an `X-Bridge-Token` header.

Windows or macOS also work: `pip install bleak`, then run the same script.

## 2. Install the plugin on the eisy

Universal Devices now runs plugins in **eisy-ui** (https://eisy.local →
Plugins). PG3x is no longer maintained, and the Java Admin Console's support
ended on December 15, 2026. Until this plugin is in the store, install it as a
local plugin:

1. Copy this folder to the eisy (e.g. `/home/admin/udi-lotuslantern-ble`), or
   use https://github.com/lcruy/udi-lotuslantern-ble.
2. In eisy-ui, create a **local store** entry for it (the local store is in
   developer mode) and install it into a free slot. eisy-ui installs plugins
   under `/var/eisyui/ns/`.
3. With the plugin running, over SSH from its folder under `/var/eisyui/ns/`:
   `sudo sh tools/install_privileges.sh` (see above). Then restart the plugin.
4. Open the plugin's **Configuration** page (custom parameters). With
   `transport=native` there is nothing else to set (`hci_node`, `addr_type`
   only if the probe said so). With `transport=bridge`, set `bridge_url` and
   `bridge_token`.
5. Press **Discover Strips** on the *Lotus Lantern* node in eisy-ui, or add a
   parameter `BE:60:65:xx:xx:xx` = `Strip name`.

### Moving from PG3 to eisy-ui

eisy-ui's **Migrate from PG3** does not move developer-mode (local) plugins,
so for this one:

1. Note your custom parameters in PG3 (strip MACs, `addr_type`, scenes).
2. Install it in eisy-ui as above, **into the same slot**, so IoX programs and
   scenes that use the strip nodes keep working, and enter the parameters.
3. Re-run `sudo sh tools/install_privileges.sh` from the new folder: eisy-ui
   may run plugins as a different user than PG3 did. `--check` confirms it.
4. Stop or remove the PG3 copy. Two copies would fight over the same strip.

The plugin itself needs no changes: eisy-ui runs PG3 plugins unchanged.

Close the Lotus Lantern phone app first — the controllers accept one Bluetooth
connection at a time.

## Nodes

**Lotus Lantern** (controller) — Online, Strips (count), Bridge
Radio (eisy Bluetooth / bridge Online / Unreachable / Not configured / Local). Commands: Discover Strips,
All On, All Off, Query.

**Lotus LED Strip** — one per strip.

| Status | Meaning |
|---|---|
| Status | 0–100 % (0 when off) — behaves like a dimmer in scenes |
| Red / Green / Blue | Last solid colour |
| Effect | Solid Color, a firmware effect, an eisy effect, a transition, or Music |
| Effect Speed | 0–100 % (firmware and eisy effects) |
| Brightness | Level used by a plain *On* |
| Link | OK / Error for the last command |
| Scene | The scene last applied (None once you change colour by hand) |
| Microphone / Mic Sensitivity | Music-mode setting |

### Colour and brightness

On (optional level), Off, Fast On/Off, Brighten, Dim, Set Brightness, Set
Color (R, G, B), Set Color Preset (12 colours), Set White Temperature
(1500–9000 K).

### Effects (Set Effect)

* **29 firmware effects** (jumps, cross-fades, gradual changes, strobes). The
  strip runs them itself; nothing else is needed once set.
* **12 eisy effects**: Breathe, Smooth Rainbow, Colour Wave, Fireplace, Candlelight, Aurora, Ocean, Meteor, Comet, Police Lights, Storm, Two-Colour Fade. The node server works these
  out and streams them to the strip ~10 times a second, so they keep the
  Bluetooth link busy (the phone app can't connect meanwhile) and stop if the
  strip drops out of range. They follow Brightness and Effect Speed live, and
  come back after Off/On or a node server restart. `effect_fps` (2–20) trades
  smoothness against radio traffic.

### Scenes (Set Scene)

One command sets brightness plus colour, white or an effect. Built in:
Bright White, Daylight, Reading, Warm Evening, Movie, Focus, Night Light, Relax, Chill, Romance, Party, Gaming, Fireplace, Candlelight, Aurora, Ocean, Christmas, Halloween.

**User Scene 1–8** come from the `scene1`…`scene8` custom parameters:

```
scene1 = kelvin=2700; brightness=35
scene2 = effect=fire; brightness=70; speed=40
scene3 = color=#FF8800; brightness=50
scene4 = firmware=jump_7_color; speed=60; brightness=100
scene5 = effect=twocolor; color=#FF0000; color2=#00C800; speed=40
```

Keys: `color`, `color2` (#RRGGBB or R,G,B), `kelvin`, `brightness`, `speed`,
`effect` (breathe, rainbow, wave, fire, candle, aurora, ocean, meteor, comet, police, storm, twocolor), `firmware` (any firmware effect
name, e.g. `fade_purple`). A mistake shows as a notice on the plugin's page.

### Transitions and alerts

* **Sunrise (minutes)** — deep orange at 1 % up to daylight at 100 %; a wake-up light.
* **Sunset (minutes)** — current brightness down to a dim ember, then off.
* **Sleep Timer (minutes)** — keep the colour, dim to nothing, then off.
  Brightness is left at its old value so the next On is normal.
* **Notify Flash (colour, flashes)** — flash, then put back exactly what was
  showing, effect included. Good for doorbells and alarms in IoX programs.

Changing colour, effect or scene cancels a transition; so does setting
Brightness by hand.

### Strip hardware

* **Music Mode (strip mic)** — Off / Classic / Soft / Dynamic / Disco, plus
  Mic Sensitivity. Uses the controller's own microphone, if it has one.
* **Fix Colour Wiring** — if red shows as green etc., pick the order that
  matches (RGB, RBG, GRB, GBR, BRG, BGR). Saved inside the strip.
* **Resend State** — push what the node shows back to the strip.

**State is a shadow.** The strip firmware does not report back (as far as
we know — `tools/eisy_ble_probe.py --mac … --query` tests whether yours
does), so the node shows what it last delivered successfully. A change made
from the IR remote or the phone app is invisible; *Resend State* puts the
strip back to what the node shows (handy in a program after a power cut).

## Tests

```bash
for t in tests/test_*.py; do python3 $t; done
```

All offline: a stand-in for `udi_interface`, fake transports, a simulated
BLEDOM GATT server for the native client, every effect and scene, and a check
that the IoX profile matches the code.

## Other open-source software for these strips

Reviewed for this node server:

* [lotus-led-python](https://github.com/AlexMelanFromRingo/lotus-led-python)
  and its Rust twin [lotus-led](https://github.com/AlexMelanFromRingo/lotus-led) —
  the frame tables (vendored), and the ideas behind breathe, rainbow, wave,
  fire, meteor, comet, sunrise/sunset, sleep timer, flash and the default
  scenes. Their audio sync, Ambilight, app/game detection and CPU heatmap
  need a PC's sound card, screen or processes, so they don't apply on an eisy.
* [elkbledom](https://github.com/dave-code-ruiz/elkbledom) (Home Assistant) —
  per-model command tables for other ELK/MELK/LEDBLE variants, eight mic
  effects, a state query some models answer, and on-device timers. Its effect
  table matches ours. The state query is what `--query` tests.
* [FergusInLondon/ELK-BLEDOM](https://github.com/FergusInLondon/ELK-BLEDOM) —
  protocol notes from the vendor app (17 parameter types, 15 commands).
* [ELK-BLEDOM-bluetooth-led-strip-controller](https://github.com/TheSylex/ELK-BLEDOM-bluetooth-led-strip-controller)
  (Rust) and [DynamicLedStrips](https://github.com/lilgallon/DynamicLedStrips)
  (C#, screen/bass reactive) — nothing new beyond the above.
* Homebridge / HomeKit: `@cagdaskemik/homekit-bledom`.
