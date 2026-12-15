# udi-lotuslantern-ble

**Control Lotus Lantern Bluetooth LED strips from your eisy.** Version 0.1.1

This plugin lets your eisy turn on, dim, colour and animate the cheap
Bluetooth LED strips that you normally set up with the **Lotus Lantern** phone
app. It uses the eisy's built-in Bluetooth, so you need no extra hardware.
Each strip becomes a node in eisy-ui that you can use in scenes and programs,
just like any other light.

What you can do:

* **On, off and dimming.** The strip behaves like a dimmer in IoX scenes.
* **Any colour**, 12 colour presets, or white from warm (1500 K) to cool (9000 K).
* **41 effects:** the strip's own 29 built-in animations plus 12 more that the
  eisy plays: Breathe, Smooth Rainbow, Colour Wave, Fireplace, Candlelight,
  Aurora, Ocean, Meteor, Comet, Police Lights, Storm and Two-Colour Fade.
* **Scenes:** 18 ready-made ones (Reading, Movie, Night Light, Party,
  Christmas, …) and 8 of your own.
* **Timed changes:** a sunrise wake-up light, a sunset fade, a sleep timer.
* **Notify Flash:** flash a colour for a doorbell or alarm, then go back to
  what was showing.
* **Music mode** using the strip's own microphone, if it has one.

---

## Will it work with my lights?

The plugin works with strips that use the common **ELK-BLEDOM** Bluetooth
controller. Those are sold under many brand names, so go by these signs
rather than the brand:

* ✅ The instructions tell you to use the **Lotus Lantern** app.
* ✅ In your phone's Bluetooth list the strip shows up as `ELK-BLEDOM`,
  `BLEDOM`, `ELK-BLEDOB`, `LEDBLE`, `ELK-BULB` or `MELK`.
* ❌ Not lights that use other apps (Govee, Philips Hue, LIFX, Magic Home,
  Happy Lighting, Triones).
* ❌ Not **Lotus Lamp X** lights. It's a different app with a different protocol.
* ❌ Not Wi-Fi or Zigbee lights. These strips are Bluetooth only.

Step 2 below checks your strip for certain before you install anything.

## What you need

* An **eisy** running eisy-ui. Your Universal Devices login opens it at
  https://eisy.local.
* The strip within about **30 feet (10 m)** of the eisy indoors. Walls and
  metal shorten that. For strips further away, see
  [Strips out of range](#strips-out-of-range).
* **SSH access** to the eisy: from a terminal, `ssh admin@eisy.local`. The
  default password is `admin` unless you changed it.
* The **Lotus Lantern app closed** on every phone and tablet while you set up.
  The strip accepts only one Bluetooth connection at a time.

---

## Setting it up

Six steps, about 15 minutes. Steps 1, 2 and 4 are typed into an SSH session
on the eisy. The rest happen in eisy-ui.

### Step 1 – Put the files on the eisy

```bash
ssh admin@eisy.local
fetch https://github.com/lcruy/udi-lotuslantern-ble/archive/refs/heads/main.zip
unzip main.zip
cd udi-lotuslantern-ble-main
```

### Step 2 – Check that the eisy can see and control your strip

Make sure the strip is powered and the Lotus Lantern app is closed. Then run:

```bash
sudo python3 tools/eisy_ble_probe.py
```

This switches on the eisy's Bluetooth LE and lists every Bluetooth device it
hears. Your strip is marked with a `*`. Copy its address, which looks like
`BE:96:4E:00:12:5C`. Then test control:

```bash
sudo python3 tools/eisy_ble_probe.py --mac BE:96:4E:00:12:5C --blink
```

The strip should turn on, show red, green and blue, then turn off, and the
output ends with **SUCCESS** and an `addr_type` (usually `public`). Note the
`addr_type`; you'll need it in Step 5.

If your strip isn't listed, or blink fails, see
[Troubleshooting](#troubleshooting) before going on.

### Step 3 – Install the plugin in eisy-ui

The plugin isn't in the Universal Devices store yet, so you install it as a
**local plugin**:

1. Open https://eisy.local and go to **Plugins**.
2. Create an entry in the **local store**, pointing it at the folder from
   Step 1, then install that entry into a free slot. The local store is
   eisy-ui's developer mode; the plugin's details are in `server.json` in
   that folder.
3. Start the plugin. A **Lotus Lantern** node appears in eisy-ui.

eisy-ui installs plugins under `/var/eisyui/ns/`, in a folder for the slot.

### Step 4 – Give the plugin permission to use Bluetooth (one time)

Plugins run as a normal user, but switching Bluetooth LE on (needed after
every reboot) and scanning need administrator rights. With the plugin
running, go to the plugin's installed folder over SSH and run:

```bash
cd /var/eisyui/ns/<your plugin's folder>
sudo sh tools/install_privileges.sh
```

The script finds the user the plugin runs as and allows that user, and only
that user, to run two programs as administrator: FreeBSD's Bluetooth tool
`hccontrol` and a small helper that clears stuck connections. Nothing else
gets extra rights. It should end with `OK: … can now run hccontrol …`.
Then **restart the plugin** in eisy-ui.

To see what's set up later, run `sudo sh tools/install_privileges.sh --check`.
To undo it, run `--remove`.

### Step 5 – Add your strip

On the plugin's **Configuration** page in eisy-ui, under custom parameters:

1. Set `addr_type` to the value Step 2 printed (usually `public`).
2. Add a parameter whose **key is the strip's address** and whose **value is
   a name**, for example `BE:96:4E:00:12:5C` = `Kitchen Strip`.
3. Save. A node with that name appears under **Lotus Lantern**.

You can also press **Discover Strips** on the Lotus Lantern node. It adds
every strip it hears.

### Step 6 – Try it

Open the strip's node in eisy-ui and try **On**, **Off**, **Set Color Preset**
and **Set Effect**. After each command **Link** should read **OK**.

---

## Using it

### The strip's status

| Status | What it shows |
|---|---|
| Status | 0–100 % (0 when off) |
| Brightness | The level a plain **On** uses |
| Red / Green / Blue | The last solid colour |
| Effect | Solid Color, an effect, a timed change, or Music |
| Effect Speed | 0–100 % |
| Scene | The last scene applied (None after you change colour by hand) |
| Microphone / Mic Sensitivity | Music-mode settings |
| Link | **OK** if the last command reached the strip, **Error** if not |

The strip can't report what it's doing, so the node shows what it last sent.
If someone changes the strip with its IR remote or the phone app, the node
won't know. **Resend State** puts the strip back to what the node shows.

### Commands

| Command | What it does |
|---|---|
| On / Off / Fast On / Fast Off | On takes an optional level |
| Brighten / Dim / Set Brightness | In steps of 10 %, or to a level |
| Set Color | Any colour as red, green, blue (0–255) |
| Set Color Preset | Red, Orange, Yellow, Green, Cyan, Blue, Purple, Magenta, Pink, Warm White, White, Cool White |
| Set White Temperature | 1500 K (candle) to 9000 K (cool daylight) |
| Set Effect / Set Effect Speed | Pick an effect; speed 0–100 % |
| Set Scene | One of 18 scenes, or User Scene 1–8 |
| Sunrise (minutes) | Deep orange at 1 % up to daylight at 100 %. A wake-up light |
| Sunset (minutes) | Warms and dims to off |
| Sleep Timer (minutes) | Keeps the colour, dims to off. The next On is back at your normal brightness |
| Notify Flash | Flash a colour 1–20 times, then restore what was showing |
| Music Mode (strip mic) | Off, Classic, Soft, Dynamic or Disco, plus Mic Sensitivity |
| Fix Colour Wiring | For strips where colours come out swapped. Saved in the strip |
| Resend State | Push the node's settings back to the strip |

The **Lotus Lantern** node has **Discover Strips**, **All On** and **All Off**.

### Two kinds of effects

* **Built-in effects** (the first 29 in the list) run inside the strip. Once
  set, the strip keeps going on its own.
* **eisy effects** (marked "(eisy)") are played by the eisy, which sends a
  new colour about 10 times a second. While one runs the phone app can't
  connect, and the effect stops if the strip goes out of range. They follow
  Brightness and Effect Speed as you change them, and they come back after
  Off/On or a plugin restart.

Changing colour, effect or scene stops whatever was running. Setting
Brightness by hand also cancels a Sunrise, Sunset or Sleep Timer.

### Scenes

Built-in scenes: Bright White, Daylight, Reading, Warm Evening, Movie, Focus,
Night Light, Relax, Chill, Romance, Party, Gaming, Fireplace, Candlelight,
Aurora, Ocean, Christmas and Halloween.

**Your own scenes:** fill in `scene1` … `scene8` on the Configuration page.
Each is a list of `key=value` pairs separated by `;`:

```
scene1 = kelvin=2700; brightness=35
scene2 = effect=fire; brightness=70; speed=40
scene3 = color=#FF8800; brightness=50
scene4 = firmware=jump_7_color; speed=60; brightness=100
scene5 = effect=twocolor; color=#FF0000; color2=#00C800; speed=40
```

| Key | Values |
|---|---|
| `brightness` | 1–100 |
| `color`, `color2` | `#RRGGBB` or `R,G,B` |
| `kelvin` | 1500–9000 |
| `effect` | breathe, rainbow, wave, fire, candle, aurora, ocean, meteor, comet, police, storm, twocolor |
| `firmware` | a built-in effect name, e.g. `fade_purple`, `jump_7_color`, `strobe_7_color` |
| `speed` | 0–100 |

Use only one of `effect`, `firmware` or `kelvin` per scene. If a scene has a
mistake, a notice on the plugin's page says what's wrong. Then use
**Set Scene → User Scene 1** and so on.

### Ideas for programs

* **Wake-up light:** at 6:30 on weekdays, *Sunrise 20*.
* **Bedtime:** at 22:30, *Sleep Timer 30*.
* **Doorbell:** when the doorbell rings, *Notify Flash* Blue, 3 flashes.
* **After a power cut:** when the eisy starts up, *Resend State*.

---

## Settings

On the plugin's Configuration page (custom parameters):

| Setting | Default | Meaning |
|---|---|---|
| *strip address* | — | Key = the strip's address, value = its name. One per strip |
| `addr_type` | `auto` | `public` or `random`; Step 2 tells you which |
| `transport` | `native` | `native` = the eisy's Bluetooth; `bridge` = a Raspberry Pi relay |
| `hci_node` | `ubt0hci` | The eisy's Bluetooth adapter. Change only for a second, USB adapter |
| `scan_seconds` | `8` | How long Discover Strips listens |
| `auto_add` | `true` | `false` lists found strips in a notice instead of adding them |
| `effect_fps` | `10` | Frames per second for eisy effects (2–20). Lower is gentler on the radio |
| `scene1` … `scene8` | empty | Your own scenes |
| `bridge_url`, `bridge_token` | — | Only for `transport=bridge` |

---

## Troubleshooting

**Link shows Error, or nothing happens**
* Close the Lotus Lantern app on every phone and tablet. The strip takes one
  connection at a time.
* Check the strip has power.
* Move it closer. About 30 ft indoors is the limit for the eisy's built-in
  Bluetooth.

**A notice says "Could not switch on Bluetooth LE" or mentions permission**
* Do Step 4 again with the plugin running. Run
  `sudo sh tools/install_privileges.sh --check` to see which user the plugin
  runs as and whether the rule matches.

**The probe doesn't list your strip**
* Check that it's powered and close, and that the app is closed.
* Run the probe again. It also lists devices without names, so the strip may
  appear with only its address.

**Blink says "did not answer"**
* The strip is probably out of range. Bring it within a few feet of the eisy
  to confirm, then find a spot in between.

**"Command disallowed" from `hccontrol`**
* A connection attempt is stuck. Clear it with
  `sudo python3 tools/eisy_ble_probe.py --cancel`.

**`ngctl list` shows no `ubt0hci`, or the probe says the Bluetooth stack is
missing**
* **Reboot the eisy.** Don't run `service bluetooth restart`: the eisy sets up
  Bluetooth its own way at boot, and that command removes it until the next
  reboot.

**The colours are wrong (red shows as green, etc.)**
* Use **Fix Colour Wiring** and try the orders until **Set Color Preset → Red**
  shows red.

**An eisy effect stopped by itself**
* After 3 failed frames in a row the effect stops and Link shows Error.
  That's usually range or the phone app. Fix the cause, then pick the effect
  again or use **Resend State**.

---

## Moving from PG3 to eisy-ui

If you installed an earlier version under PG3: Universal Devices no longer
maintains PG3x, and eisy-ui's **Migrate from PG3** doesn't move local
(developer) plugins. Do it by hand:

1. Write down your custom parameters in PG3: strip addresses and names,
   `addr_type`, and any scenes.
2. Install the plugin in eisy-ui (Step 3) **into the same slot**, so programs
   and scenes that use the strip nodes keep working. Enter the parameters.
3. Do Step 4 again from the new folder. eisy-ui may run plugins as a
   different user than PG3 did.
4. Stop and remove the PG3 copy. Two copies would fight over the strip.

---

## Strips out of range

For strips beyond the eisy's reach, either:

* **Add a USB Bluetooth adapter** on an extension cable and set `hci_node` to
  it (usually `ubt1hci`). It must show up in `ngctl list`; not every adapter
  works on FreeBSD.
* **Use the bridge:** a small program for a Raspberry Pi near the strips. The
  eisy sends it commands over your network.

Setting up the bridge on any Pi with built-in Bluetooth (3B+, 4, 5, Zero 2 W)
running Raspberry Pi OS:

```bash
mkdir -p ~/lotus-bridge && cd ~/lotus-bridge
# copy bridge/lotus_bridge.py here, then:
python3 -m venv venv
venv/bin/pip install bleak
venv/bin/python lotus_bridge.py --port 8765 --token change-me -v
```

Check it from another computer:
`curl -H 'X-Bridge-Token: change-me' 'http://PI-IP:8765/scan?timeout=8'`.
To start it at boot, edit and install `bridge/lotus-bridge.service`; the
instructions are at the top of that file. Then set `transport=bridge`,
`bridge_url=http://PI-IP:8765` and `bridge_token=change-me` in the plugin.

Today one plugin uses one transport for all its strips.

---

## How it works

Each command becomes a 9-byte message that the plugin writes to the strip
over Bluetooth LE. The message formats come from
[lotus-led-python](https://github.com/AlexMelanFromRingo/lotus-led-python)
(MIT), whose `protocol.py` is included unchanged in `lotus_led/`.

The usual Python Bluetooth library (`bleak`) doesn't run on FreeBSD, which is
what the eisy runs. FreeBSD's own Bluetooth stack can still scan and connect
to LE devices, so `transports/freebsd_ble.py` adds a small client that finds
the strip's control channel and writes to it. It's been tested on an eisy
with FreeBSD 14.3 and its built-in Intel Bluetooth 5.2 adapter.

The strip doesn't report its state back (as far as we know). To test whether
yours does, run
`sudo python3 tools/eisy_ble_probe.py --mac <address> --no-scan --query` and
open an issue with the output.

## For developers

```bash
for t in tests/test_*.py; do python3 $t; done
```

The tests run offline. They use a stand-in for `udi_interface`, fake
transports, a simulated strip for the Bluetooth client, every effect and
scene, and a check that the eisy-ui profile matches the code.

| Folder | Contents |
|---|---|
| `nodes/` | The Lotus Lantern and strip nodes, effects and scenes |
| `transports/` | Native eisy Bluetooth, the bridge client, and Linux (`local`) |
| `lotus_led/` | Message formats from lotus-led-python |
| `profile/` | Node definitions and names shown in eisy-ui |
| `tools/` | The probe, the permission script and the cancel helper |
| `bridge/` | The Raspberry Pi bridge |

## Other open-source projects for these strips

* [lotus-led-python](https://github.com/AlexMelanFromRingo/lotus-led-python)
  and its Rust twin [lotus-led](https://github.com/AlexMelanFromRingo/lotus-led).
  This plugin uses its message formats, and its software modes inspired the
  eisy effects and default scenes.
* [elkbledom](https://github.com/dave-code-ruiz/elkbledom) for Home Assistant,
  with tables for many other ELK, MELK and LEDBLE models.
* [FergusInLondon/ELK-BLEDOM](https://github.com/FergusInLondon/ELK-BLEDOM),
  protocol notes taken from the vendor app.
* [ELK-BLEDOM-bluetooth-led-strip-controller](https://github.com/TheSylex/ELK-BLEDOM-bluetooth-led-strip-controller)
  (Rust) and [DynamicLedStrips](https://github.com/lilgallon/DynamicLedStrips) (C#).
* Homebridge / HomeKit: `@cagdaskemik/homekit-bledom`.

## License

MIT. See `LICENSE`. `lotus_led/protocol.py` is © Alex Melan, MIT; see
`lotus_led/LICENSE`.
