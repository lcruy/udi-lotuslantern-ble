# Lotus Lantern (BLEDOM / ELK-BLEDOM) configuration

By default (`transport=native`) the node server uses the eisy's own
Bluetooth adapter — no extra hardware. Strips need to be within Bluetooth
range of the eisy (roughly 10 m indoors). For strips further away, run
**lotus_bridge.py** on a Raspberry Pi near them and set `transport=bridge`.

| Parameter | Meaning |
|---|---|
| `transport` | `native` (eisy Bluetooth, default), `bridge` (Raspberry Pi relay) or `local` (PG3 on Linux) |
| `hci_node` | Native only: the Bluetooth HCI node, normally `ubt0hci` (`ngctl list`) |
| `addr_type` | Native only: `auto`, `public` or `random` — the probe tool reports which one works |
| `bridge_url` | Bridge only: e.g. `http://192.168.1.50:8765` |
| `bridge_token` | Must match the bridge's `--token` / `LOTUS_BRIDGE_TOKEN`. Leave blank if the bridge has none. |
| `scan_seconds` | How long **Discover Strips** listens for (default 8) |
| `auto_add` | `true` adds every strip found; `false` lists them in a notice instead |
| `effect_fps` | Frames per second for eisy effects, 2–20 (default 10) |
| `scene1` … `scene8` | User Scene 1–8, e.g. `effect=fire; brightness=70; speed=40` |

## One-time setup (native)

Plugins run as a normal user (`admin` under PG3; eisy-ui may use another),
but switching Bluetooth LE on, scanning and
clearing a stuck connection need root. Once, over SSH, from the plugin's
folder (eisy-ui: under /var/eisyui/ns/), with the plugin running:

    sudo sh tools/install_privileges.sh

It finds the user the plugin runs as and lets only that user run FreeBSD's
`hccontrol` and a small root-owned helper
without a password. `--check` shows the user and the rule; `--remove` undoes it. Run it again
after moving the plugin from PG3 to eisy-ui.

## Adding strips

* Press **Discover Strips** on the Lotus Lantern node in eisy-ui, or
* add a parameter whose **key is the strip's MAC address** and whose value is
  its name, e.g. `BE:60:65:12:34:56` = `Kitchen Cabinets`.

## User scenes

Each `sceneN` is `key=value` pairs separated by `;`:

    scene1 = kelvin=2700; brightness=35
    scene2 = effect=fire; brightness=70; speed=40
    scene3 = color=#FF8800; brightness=50
    scene4 = firmware=jump_7_color; speed=60

Keys: `color`, `color2`, `kelvin`, `brightness`, `speed`, `effect`
(breathe, rainbow, wave, fire, candle, aurora, ocean, meteor, comet, police,
storm, twocolor) and `firmware` (e.g. fade_purple, strobe_7_color). Use one of
`effect`, `firmware` or `kelvin` per scene.

## Things to know

* **Close the Lotus Lantern phone app.** The controller accepts one Bluetooth
  connection at a time. The node server lets go after 60 s idle so the app can
  connect again.
* **Range** from the eisy's internal adapter is about 30 ft indoors. Use the
  bridge for strips further away.
* The strip never reports its state. The node shows what was last delivered;
  if someone uses the remote or the app, run **Resend State** (or a program)
  to put it back.
* **eisy effects** (marked "(eisy)" in Set Effect) are streamed from the eisy
  and keep the Bluetooth link busy while they run; firmware effects run in
  the strip by themselves.
* **Link = Error** means the last command did not arrive — check range,
  power, and that the phone app is closed.
