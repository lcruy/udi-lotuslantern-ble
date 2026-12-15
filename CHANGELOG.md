# Changelog

## 0.1.1 — 2026-12-15

Ready for eisy-ui plugins. No changes to strip control.

- `tools/install_privileges.sh` now finds the user the running plugin runs
  as (eisy-ui may not use `admin`), adds `--check` to show that user and the
  installed rule, and skips the sudo rule if the plugin runs as root.
- Permission notices name the plugin's actual user.
- Docs: installing as a local plugin in eisy-ui, moving from PG3 to eisy-ui
  (same slot, re-run the privilege script), and eisy-ui in place of the
  retired Admin Console.

## 0.1.0 — 2026-10-12

New features, after reviewing lotus-led-python, lotus-led (Rust), elkbledom
(Home Assistant), FergusInLondon/ELK-BLEDOM and two other controllers.

- **12 eisy effects** streamed from the node server: Breathe, Smooth Rainbow, Colour Wave, Fireplace, Candlelight, Aurora, Ocean, Meteor, Comet, Police Lights, Storm, Two-Colour Fade. They
  follow Brightness and Effect Speed live, resume after Off/On and restarts,
  and stop cleanly on any new colour/effect command or after 3 failed frames.
  New `effect_fps` parameter (2–20, default 10).
- **Scenes**: Set Scene with 18 built-in scenes (Bright White, Daylight, Reading, Warm Evening, Movie, Focus, Night Light, Relax, Chill, Romance, Party, Gaming, Fireplace, Candlelight, Aurora, Ocean, Christmas, Halloween) and
  User Scene 1–8 from the `scene1`…`scene8` parameters. New Scene status.
- **Transitions**: Sunrise, Sunset and Sleep Timer (1–120 minutes).
- **Notify Flash**: flash a colour 1–20 times, then restore what was showing.
- **Music Mode** using the strip's own mic (Classic/Soft/Dynamic/Disco) and
  Mic Sensitivity. New Microphone and Mic Sensitivity status.
- **Fix Colour Wiring**: set the RGB pin order for strips with swapped colours.
- Probe: `--query` lists the strip's GATT characteristics, reads its firmware
  id and tests whether it answers a state query on FFF4; `--no-scan`.
- Stuck-connect cancel now runs only after a failed or timed-out connect,
  not at every start (stops the "HCI command failed" lines in dmesg).
- Tests: effects/scenes/transitions/mic/pin order, GATT read and
  notifications, and a profile-vs-code consistency check.

## 0.0.4 — 2026-10-11

First working control from a real eisy (FreeBSD 14.3, Intel BT 5.2): blink
test passed at ~30 ft; fails at ~35 ft.

- **Runs without root.** PG3 runs the node server as `admin`. New one-time
  `tools/install_privileges.sh` adds a sudo rule for exactly `hccontrol` and a
  root-owned cancel helper (`tools/hci_cancel.py`, installed to
  `/usr/local/libexec/lotuslantern-hci-cancel`).
- **sudo is found under PG3's minimal PATH** (`/usr/local/bin/sudo`).
  Previously hccontrol ran without sudo and LE could not be switched on.
- Scan output is captured through a pseudo-terminal instead of stdbuf, which
  sudo would defeat.
- The PG3 notice now points to the one-time fix.
- Docs: privilege setup and measured range.

## 0.0.3 — 2026-10-11

- **Stuck connection attempts are now cancelled.** When a connect timed out,
  the adapter kept trying in the background, so every later attempt failed
  with "Command disallowed". The transport now sends HCI LE Create
  Connection Cancel on timeout and at start-up (raw HCI socket; hccontrol has
  no command for it).
- Connect timeout raised from 12 s to 20 s.
- Probe tool: clears stuck attempts before connecting, `--cancel` to clear
  one on its own, and stops with a "reboot the eisy" message if the HCI node
  is missing.
- Removed advice to run `service bluetooth restart`: it fails on the eisy
  and removes the Bluetooth stack until reboot.

## 0.0.2 — 2026-10-11

Fixes from the first probe run on a real eisy (FreeBSD 14.3, Intel BT 5.2).

- **LE is now switched on before use.** The eisy's adapter starts with
  "LE Host support: 00" and no LE events enabled, so scans heard nothing and
  connects could not complete. The native transport now runs
  `hccontrol write_le_host_support 1 0` and `hccontrol le_enable enable` at
  start-up (and again if they failed). Classic Bluetooth is unaffected.
- **Scan results are no longer lost on timeout.** hccontrol's output is
  line-buffered with stdbuf(1), and the whole process group is stopped when
  the scan time runs out.
- The probe tool shows LE host support before/after, and lists every LE
  device it hears, marking the ones that look like Lotus Lantern strips.
- A notice appears in PG3 if LE could not be switched on.

## 0.0.1 — 2026-10-11

First release, renamed from the working name `udi-lotus-pg3`.

- Controls BLEDOM / ELK-BLEDOM strips (Lotus Lantern app): on/off, dimming,
  RGB colour, 12 presets, white temperature, 29 firmware effects, effect speed.
- `transport=native` (default on eisy): uses the eisy's built-in Bluetooth
  through FreeBSD's kernel stack. Not yet tested on real hardware.
- `transport=bridge`: optional Raspberry Pi BLE relay for strips out of range.
- `tools/eisy_ble_probe.py` to check the eisy's Bluetooth before installing.
