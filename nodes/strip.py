"""One BLEDOM / ELK-BLEDOM ("Lotus Lantern") strip as an ISY/IoX node.

The controller cannot report its own state -- the firmware never answers --
so every driver here is a *shadow*: what we last delivered successfully. The
drivers only change after the transport confirms the write, so the admin
console never shows a colour that did not reach the strip.

Three kinds of output:
  * solid colour and the 29 firmware animations: one write, then the strip
    runs on its own;
  * the eisy's own effects and transitions (nodes/effects.py): an
    _EffectRunner streams colour frames for as long as they run;
  * the strip's own microphone (music mode): firmware, set and forget.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from typing import Callable, Dict, List, Optional, Tuple

import udi_interface

from lotus_led.protocol import HWMode, MicEq, Pkt, cct_to_rgb, hw_mode_from_name
from transports import TransportError

from . import effects as fx

LOGGER = udi_interface.LOGGER

#: GV4 value -> firmware animation. 0 means "solid colour, no animation".
MODE_BY_INDEX: Dict[int, HWMode] = {m.index + 1: m for m in HWMode}

#: SETPRESET choices -> RGB. Order must match the PRESET nls entries.
PRESETS: List[Tuple[str, Tuple[int, int, int]]] = [
    ("Red", (255, 0, 0)),
    ("Orange", (255, 100, 0)),
    ("Yellow", (255, 200, 0)),
    ("Green", (0, 255, 0)),
    ("Cyan", (0, 255, 255)),
    ("Blue", (0, 0, 255)),
    ("Purple", (160, 0, 255)),
    ("Magenta", (255, 0, 160)),
    ("Pink", (255, 80, 120)),
    ("Warm White", (255, 170, 80)),
    ("White", (255, 255, 255)),
    ("Cool White", (200, 220, 255)),
]

#: SETMIC choices: 0 off, then the vendor app's four equaliser profiles.
MIC_MODES = [None, MicEq.CLASSIC, MicEq.SOFT, MicEq.DYNAMIC, MicEq.DISCO]

#: SETPINORDER choices; the letters say which colour each output pin drives.
PIN_ORDERS = ["RGB", "RBG", "GRB", "GBR", "BRG", "BGR"]

TRANSITION_INDEXES = (fx.Sunrise.index, fx.Sunset.index, fx.SleepTimer.index, fx.Notify.index)

LINK_UNKNOWN, LINK_OK, LINK_ERROR = 0, 1, 2
DIM_STEP = 10
EFFECT_FAILURES_BEFORE_STOP = 3


def _int(value, default: int = 0) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, int(value)))


def _query_param(command: dict, pid: str, default=None):
    """Read a named parameter from a PG3 command.

    Multi-parameter commands arrive as ``{'query': {'R.uom100': '255', ...}}``.
    """
    for key, value in (command.get("query") or {}).items():
        if key.split(".", 1)[0] == pid:
            return value
    return default


class _Worker:
    """Delivers jobs to one strip in order, off the PG3 input thread.

    A job has a *kind*. If a newer job of the same kind is already queued when
    an older one comes up, the older one is dropped -- dragging a slider in
    the admin console then sends the final value, not every step on the way.
    """

    def __init__(self, name: str):
        self._jobs: deque = deque()
        self._cv = threading.Condition()
        self._stopped = False
        self._thread = threading.Thread(target=self._run, name=f"strip-{name}", daemon=True)
        self._thread.start()

    def submit(self, kind: str, fn: Callable[[], None]) -> None:
        with self._cv:
            self._jobs.append((kind, fn))
            self._cv.notify()

    def stop(self) -> None:
        with self._cv:
            self._stopped = True
            self._cv.notify()

    def _run(self) -> None:
        while True:
            with self._cv:
                while not self._jobs and not self._stopped:
                    self._cv.wait()
                if self._stopped:
                    return
                kind, fn = self._jobs.popleft()
                superseded = any(k == kind for k, _ in self._jobs)
            if superseded:
                continue
            try:
                fn()
            except Exception:  # noqa: BLE001 - one bad job must not kill the worker
                LOGGER.exception("strip job '%s' failed", kind)


class _EffectRunner:
    """Streams an eisy effect or transition to one strip on its own thread."""

    def __init__(self, strip: "LotusStrip", effect, on_done: Optional[Callable[[], None]] = None):
        self.strip = strip
        self.effect = effect
        self.on_done = on_done
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, name=f"fx-{strip.address}", daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self, wait: float = 3.0) -> None:
        self._stop.set()
        if threading.current_thread() is not self._thread:
            self._thread.join(wait)

    @property
    def running(self) -> bool:
        return self._thread.is_alive() and not self._stop.is_set()

    def _run(self) -> None:
        strip, effect = self.strip, self.effect
        is_transition = isinstance(effect, fx.Transition)
        fps = min(effect.fps, float(strip.controller.effect_fps())) if not is_transition else effect.fps
        interval = 1.0 / max(0.5, fps)
        start = last = time.monotonic()
        phase, failures, sent_level = 0.0, 0, None
        while not self._stop.is_set():
            now = time.monotonic()
            dt, last = now - last, now
            frames: List[bytearray] = []
            if is_transition:
                t = now - start
                if t >= effect.duration:
                    break
                rgb, level = effect.step(t)
            else:
                phase += dt * fx.speed_factor(strip.speed)
                rgb, level = effect.frame(phase, dt), strip.level
            if level is not None and level != sent_level:
                frames.append(Pkt.brightness(level))
            if rgb is not None:
                frames.append(Pkt.color_streaming(*rgb))
            if frames:
                transport = strip.controller.transport
                try:
                    if transport is None:
                        raise TransportError("no transport configured")
                    transport.write(strip.mac, [bytes(f) for f in frames])
                    failures, sent_level = 0, (level if level is not None else sent_level)
                    if _int(strip.getDriver("GV7")) != LINK_OK:
                        strip.setDriver("GV7", LINK_OK)
                except TransportError as exc:
                    failures += 1
                    LOGGER.warning("%s: effect frame failed (%d/%d): %s", strip.name, failures,
                                   EFFECT_FAILURES_BEFORE_STOP, exc)
                    if failures >= EFFECT_FAILURES_BEFORE_STOP:
                        strip.setDriver("GV7", LINK_ERROR)
                        strip.controller.strip_failed(strip, f"effect stopped: {exc}")
                        return
                    self._stop.wait(1.0)
                    continue
            self._stop.wait(max(0.0, interval - (time.monotonic() - now)))
        if not self._stop.is_set() and self.on_done is not None:
            try:
                self.on_done()
            except Exception:  # noqa: BLE001
                LOGGER.exception("%s: effect finish failed", strip.name)


class LotusStrip(udi_interface.Node):
    id = "lotusled"

    drivers = [
        {"driver": "ST", "value": 0, "uom": 51, "name": "Status"},
        {"driver": "GV1", "value": 255, "uom": 100, "name": "Red"},
        {"driver": "GV2", "value": 255, "uom": 100, "name": "Green"},
        {"driver": "GV3", "value": 255, "uom": 100, "name": "Blue"},
        {"driver": "GV4", "value": 0, "uom": 25, "name": "Effect"},
        {"driver": "GV5", "value": 50, "uom": 51, "name": "Effect Speed"},
        {"driver": "GV6", "value": 100, "uom": 51, "name": "Brightness"},
        {"driver": "GV7", "value": 0, "uom": 25, "name": "Link"},
        {"driver": "GV8", "value": 0, "uom": 25, "name": "Scene"},
        {"driver": "GV9", "value": 0, "uom": 25, "name": "Microphone"},
        {"driver": "GV10", "value": 70, "uom": 51, "name": "Mic Sensitivity"},
    ]

    def __init__(self, polyglot, primary, address, name, mac: str, controller):
        super().__init__(polyglot, primary, address, name)
        self.poly = polyglot
        self.mac = mac
        self.controller = controller
        self._lock = threading.Lock()
        self._runner: Optional[_EffectRunner] = None
        # Seed the shadow from the values PG3 restored out of its database.
        self.power = _int(self.getDriver("ST")) > 0
        self.rgb = (_int(self.getDriver("GV1"), 255), _int(self.getDriver("GV2"), 255),
                    _int(self.getDriver("GV3"), 255))
        self.mode = _int(self.getDriver("GV4"))
        self.speed = _int(self.getDriver("GV5"), 50)
        self.level = _int(self.getDriver("GV6"), 100) or 100
        self.scene = _int(self.getDriver("GV8"))
        self.mic = _int(self.getDriver("GV9"))
        self.mic_sens = _int(self.getDriver("GV10"), 70)
        self._mic_sens_wanted = self.mic_sens  # latest requested, before it is confirmed
        self.color2: Optional[Tuple[int, int, int]] = None
        if self.mode in TRANSITION_INDEXES:
            self.mode = 0  # a transition does not survive a restart
        self._worker = _Worker(address)
        self.poly.subscribe(self.poly.START, self.start, address)

    # ── lifecycle ─────────────────────────────────────────────────────────────

    def start(self):
        LOGGER.info("strip %s (%s) ready", self.name, self.mac)
        self.setDriver("GV7", LINK_UNKNOWN)
        if self.power and self.mode in fx.SOFTWARE_EFFECTS:
            LOGGER.info("%s: resuming %s", self.name, fx.SOFTWARE_EFFECTS[self.mode].label)
            self._deliver("state", self._state_frames(), lambda: None, then=self._resume_effect)

    def stop(self):
        self._stop_effect()
        self._worker.stop()

    # ── effects ───────────────────────────────────────────────────────────────

    def _stop_effect(self) -> None:
        runner, self._runner = self._runner, None
        if runner is not None:
            runner.stop()

    def _start_runner(self, effect, on_done=None) -> None:
        self._stop_effect()
        self._runner = _EffectRunner(self, effect, on_done)
        self._runner.start()

    def _resume_effect(self) -> None:
        cls = fx.SOFTWARE_EFFECTS.get(self.mode)
        if cls is not None and self.power:
            self._start_runner(cls(self.rgb, self.color2))

    # ── delivery ──────────────────────────────────────────────────────────────

    def _deliver(self, kind: str, frames: List[bytearray], on_ok: Callable[[], None],
                 then: Optional[Callable[[], None]] = None, stops_effect: bool = True) -> None:
        """Queue frames for the strip; ``on_ok`` updates the shadow once they land.

        ``then`` runs after a successful write (e.g. start an eisy effect).
        Anything that changes what the strip shows stops a running effect --
        at once, and again when the job runs, so a job queued earlier cannot
        restart one underneath it.
        """
        if stops_effect:
            self._stop_effect()

        def job():
            if stops_effect:
                self._stop_effect()
            transport = self.controller.transport
            if transport is None:
                LOGGER.error("%s: no transport configured -- check the node server settings", self.name)
                self.setDriver("GV7", LINK_ERROR)
                return
            try:
                if frames:
                    transport.write(self.mac, [bytes(f) for f in frames])
            except TransportError as exc:
                LOGGER.error("%s (%s): %s", self.name, self.mac, exc)
                self.setDriver("GV7", LINK_ERROR)
                self.controller.strip_failed(self, str(exc))
                return
            with self._lock:
                on_ok()
            self.setDriver("GV7", LINK_OK)
            self.controller.strip_ok(self)
            self._report()
            if then is not None:
                then()

        self._worker.submit(kind, job)

    def _report(self) -> None:
        self.setDriver("ST", self.level if self.power else 0)
        self.setDriver("GV1", self.rgb[0])
        self.setDriver("GV2", self.rgb[1])
        self.setDriver("GV3", self.rgb[2])
        self.setDriver("GV4", self.mode)
        self.setDriver("GV5", self.speed)
        self.setDriver("GV6", self.level)
        self.setDriver("GV8", self.scene)
        self.setDriver("GV9", self.mic)
        self.setDriver("GV10", self.mic_sens)

    def _mic_off_prefix(self) -> List[bytearray]:
        """If the microphone is driving the strip, hand control back first."""
        return [Pkt.mic_enabled(False)] if self.mic else []

    def _state_frames(self) -> List[bytearray]:
        """Everything needed to put the strip into our shadow state.

        For an eisy effect this only restores power and brightness; the
        caller restarts the effect afterwards.
        """
        frames = [Pkt.power(self.power)]
        if not self.power:
            return frames
        frames.append(Pkt.brightness(self.level))
        if self.mic and self.mode == fx.MIC_MODE_INDEX:
            frames += [Pkt.mic_eq(MIC_MODES[self.mic]), Pkt.mic_sensitivity(self.mic_sens),
                       Pkt.mic_enabled(True)]
        elif self.mode in MODE_BY_INDEX:
            frames += [Pkt.speed(self.speed), Pkt.hw_mode(MODE_BY_INDEX[self.mode])]
        elif self.mode not in fx.SOFTWARE_EFFECTS:
            frames.append(Pkt.color(*self.rgb))
        return frames

    # ── power and brightness ──────────────────────────────────────────────────

    def cmd_on(self, command=None):
        value = (command or {}).get("value")
        level = _clamp(_int(value), 0, 100) if value not in (None, "") else self.level
        if level == 0:
            return self.cmd_off(command)

        def ok():
            self.power, self.level = True, level

        # An eisy effect was running when the strip went off: bring it back.
        resume = self._resume_effect if self.mode in fx.SOFTWARE_EFFECTS else None
        self._deliver("power", [Pkt.power_on(), Pkt.brightness(level)], ok, then=resume)

    def cmd_off(self, command=None):
        def ok():
            self.power = False

        self._deliver("power", [Pkt.power_off()], ok)

    def cmd_fast_on(self, command=None):
        self.cmd_on({"value": 100})

    def cmd_brt(self, command=None):
        self.cmd_on({"value": min(100, (self.level if self.power else 0) + DIM_STEP)})

    def cmd_dim(self, command=None):
        current = self.level if self.power else 0
        target = max(0, current - DIM_STEP)
        if target == 0:
            self.cmd_off()
        else:
            self.cmd_on({"value": target})

    def cmd_set_brightness(self, command):
        level = _clamp(_int(command.get("value"), self.level), 1, 100)

        def ok():
            self.level = level

        # A looping effect keeps running and picks the new level up; a
        # transition owns brightness, so changing it by hand cancels one.
        runner = self._runner
        transition = runner is not None and runner.running and isinstance(runner.effect, fx.Transition)
        self._deliver("brightness", [Pkt.brightness(level)], ok, stops_effect=transition)

    # ── colour ────────────────────────────────────────────────────────────────

    def _set_rgb(self, rgb: Tuple[int, int, int]) -> None:
        def ok():
            self.power, self.rgb, self.mode, self.scene, self.mic = True, rgb, 0, 0, 0

        self._deliver("color", self._mic_off_prefix() + [Pkt.power_on(), Pkt.color(*rgb)], ok)

    def cmd_set_color(self, command):
        rgb = tuple(_clamp(_int(_query_param(command, p, cur)), 0, 255)
                    for p, cur in zip(("R", "G", "B"), self.rgb))
        self._set_rgb(rgb)  # type: ignore[arg-type]

    def cmd_set_preset(self, command):
        index = _int(command.get("value"), -1)
        if not 0 <= index < len(PRESETS):
            LOGGER.error("%s: unknown preset %s", self.name, command.get("value"))
            return
        self._set_rgb(PRESETS[index][1])

    def cmd_set_ct(self, command):
        kelvin = _clamp(_int(command.get("value"), 4000), 1500, 9000)
        self._set_rgb(cct_to_rgb(kelvin))

    # ── effects ───────────────────────────────────────────────────────────────

    def _start_software_effect(self, index: int, color2=None, scene: int = 0) -> None:
        cls = fx.SOFTWARE_EFFECTS[index]

        def ok():
            self.power, self.mode, self.scene, self.mic, self.color2 = True, index, scene, 0, color2

        frames = self._mic_off_prefix() + [Pkt.power_on(), Pkt.brightness(self.level)]
        self._deliver("color", frames, ok, then=lambda: self._start_runner(cls(self.rgb, self.color2)))

    def _start_firmware_effect(self, index: int, scene: int = 0) -> None:
        mode, speed = MODE_BY_INDEX[index], self.speed

        def ok():
            self.power, self.mode, self.scene, self.mic = True, index, scene, 0

        # The firmware wants speed as its own frame, sent before the mode.
        self._deliver("color", self._mic_off_prefix() + [Pkt.power_on(), Pkt.speed(speed),
                                                         Pkt.hw_mode(mode)], ok)

    def cmd_set_mode(self, command):
        index = _int(command.get("value"), -1)
        if index == 0:
            return self._set_rgb(self.rgb)
        if index in MODE_BY_INDEX:
            return self._start_firmware_effect(index)
        if index in fx.SOFTWARE_EFFECTS:
            return self._start_software_effect(index)
        LOGGER.error("%s: unknown effect %s", self.name, command.get("value"))

    def cmd_set_speed(self, command):
        speed = _clamp(_int(command.get("value"), self.speed), 0, 100)

        def ok():
            self.speed = speed

        # Firmware animations need the frame; eisy effects just read self.speed.
        frames = [Pkt.speed(speed)] if self.mode in MODE_BY_INDEX else []
        self._deliver("speed", frames, ok, stops_effect=False)

    # ── scenes ────────────────────────────────────────────────────────────────

    def apply_scene(self, index: int, spec: dict) -> None:
        """Brightness first, then colour, white, firmware or eisy effect."""
        level = spec.get("brightness", self.level)
        speed = spec.get("speed", self.speed)
        if "kelvin" in spec:
            rgb = cct_to_rgb(spec["kelvin"])
        else:
            rgb = spec.get("color", self.rgb)

        def set_levels():
            self.level, self.speed, self.rgb = level, speed, tuple(rgb)

        head = self._mic_off_prefix() + [Pkt.power_on(), Pkt.brightness(level)]
        if "firmware" in spec:
            idx = hw_mode_from_name(spec["firmware"]).index + 1

            def ok():
                set_levels()
                self.power, self.mode, self.scene, self.mic = True, idx, index, 0

            self._deliver("color", head + [Pkt.speed(speed), Pkt.hw_mode(MODE_BY_INDEX[idx])], ok)
        elif "effect" in spec:
            idx = fx.EFFECT_BY_KEY[spec["effect"]]
            cls, color2 = fx.SOFTWARE_EFFECTS[idx], spec.get("color2")

            def ok():
                set_levels()
                self.power, self.mode, self.scene, self.mic, self.color2 = True, idx, index, 0, color2

            self._deliver("color", head, ok, then=lambda: self._start_runner(cls(self.rgb, color2)))
        else:
            def ok():
                set_levels()
                self.power, self.mode, self.scene, self.mic = True, 0, index, 0

            self._deliver("color", head + [Pkt.color(*rgb)], ok)

    def cmd_set_scene(self, command):
        index = _int(command.get("value"), -1)
        if index in fx.BUILTIN_SCENES:
            label, spec = fx.BUILTIN_SCENES[index]
        else:
            slot = index - fx.USER_SCENE_FIRST + 1
            spec, error = self.controller.user_scene(slot)
            label = f"User Scene {slot}"
            if spec is None:
                LOGGER.error("%s: %s: %s", self.name, label, error)
                self.controller.Notices[f"scene{slot}"] = f"{label}: {error}"
                return
        LOGGER.info("%s: scene %s", self.name, label)
        self.apply_scene(index, spec)

    # ── transitions ───────────────────────────────────────────────────────────

    def _run_transition(self, transition: fx.Transition, finish: Callable[[], None]) -> None:
        def ok():
            self.power, self.mode, self.scene, self.mic = True, transition.index, 0, 0

        frames = self._mic_off_prefix() + [Pkt.power_on()]
        self._deliver("color", frames, ok, then=lambda: self._start_runner(transition, finish))

    def cmd_sunrise(self, command):
        minutes = _clamp(_int(command.get("value"), 20), 1, 120)
        t = fx.Sunrise(minutes * 60)

        def finish():
            rgb, level = t.step(t.duration)
            self._deliver("color", [Pkt.color(*rgb), Pkt.brightness(level)],
                          lambda: self._finish_transition(True, rgb, level), stops_effect=False)

        self._run_transition(t, finish)

    def cmd_sunset(self, command):
        minutes = _clamp(_int(command.get("value"), 20), 1, 120)
        start_level = self.level
        t = fx.Sunset(minutes * 60, start_level)

        def finish():
            # Off, and leave Brightness where it was so the next On is normal.
            self._deliver("power", [Pkt.power_off(), Pkt.brightness(start_level)],
                          lambda: self._finish_transition(False, self.rgb, start_level), stops_effect=False)

        self._run_transition(t, finish)

    def cmd_sleep(self, command):
        minutes = _clamp(_int(command.get("value"), 30), 1, 120)
        start_level = self.level
        t = fx.SleepTimer(minutes * 60, start_level)

        def finish():
            self._deliver("power", [Pkt.power_off(), Pkt.brightness(start_level)],
                          lambda: self._finish_transition(False, self.rgb, start_level), stops_effect=False)

        self._run_transition(t, finish)

    def _finish_transition(self, power: bool, rgb, level: int) -> None:
        self.power, self.rgb, self.level, self.mode = power, tuple(rgb), level, 0

    def cmd_notify(self, command):
        """Flash a colour, then put back whatever was showing."""
        preset = _clamp(_int(_query_param(command, "C", 0)), 0, len(PRESETS) - 1)
        count = _clamp(_int(_query_param(command, "N", 3)), 1, 20)
        t = fx.Notify(PRESETS[preset][1], count)
        saved = (self.power, self.rgb, self.mode, self.level, self.scene, self.mic, self.color2)

        def restore():
            (self.power, self.rgb, self.mode, self.level, self.scene, self.mic, self.color2) = saved
            if self.mode in TRANSITION_INDEXES:
                self.mode = 0  # the flash interrupted a transition; don't pretend it's still running
            resume = self._resume_effect if self.mode in fx.SOFTWARE_EFFECTS else None
            self._deliver("state", self._state_frames(), lambda: None, then=resume, stops_effect=False)

        frames = self._mic_off_prefix() + [Pkt.power_on()]
        self._deliver("notify", frames, lambda: None, then=lambda: self._start_runner(t, restore))

    # ── microphone, wiring, resend ────────────────────────────────────────────

    def cmd_set_mic(self, command):
        choice = _clamp(_int(command.get("value"), 0), 0, len(MIC_MODES) - 1)
        if choice == 0:
            def ok_off():
                self.mic = 0
                if self.mode == fx.MIC_MODE_INDEX:
                    self.mode = 0

            frames = [Pkt.mic_enabled(False), Pkt.power(self.power)]
            if self.power:
                frames += [Pkt.brightness(self.level), Pkt.color(*self.rgb)]
            return self._deliver("color", frames, ok_off)

        def ok():
            self.power, self.mic, self.mode, self.scene = True, choice, fx.MIC_MODE_INDEX, 0

        self._deliver("color", [Pkt.power_on(), Pkt.mic_eq(MIC_MODES[choice]),
                                Pkt.mic_sensitivity(self._mic_sens_wanted), Pkt.mic_enabled(True)], ok)

    def cmd_set_mic_sens(self, command):
        sens = _clamp(_int(command.get("value"), self.mic_sens), 0, 100)
        self._mic_sens_wanted = sens

        def ok():
            self.mic_sens = sens

        self._deliver("micsens", [Pkt.mic_sensitivity(sens)], ok, stops_effect=False)

    def cmd_set_pin_order(self, command):
        """Fix strips whose colours come out swapped. Saved in the strip itself."""
        order = PIN_ORDERS[_clamp(_int(command.get("value"), 0), 0, len(PIN_ORDERS) - 1)]
        pins = ["RGB".index(c) + 1 for c in order]
        LOGGER.info("%s: pin order %s", self.name, order)
        self._deliver("pins", [Pkt.pin_order(*pins)], lambda: None, stops_effect=False)

    def cmd_resend(self, command=None):
        """Push the whole shadow state -- use after the strip lost power."""
        resume = self._resume_effect if self.mode in fx.SOFTWARE_EFFECTS else None
        self._deliver("state", self._state_frames(), lambda: None, then=resume)

    def query(self, command=None):
        self.reportDrivers()

    commands = {
        "DON": cmd_on,
        "DOF": cmd_off,
        "DFON": cmd_fast_on,
        "DFOF": cmd_off,
        "BRT": cmd_brt,
        "DIM": cmd_dim,
        "SETBRT": cmd_set_brightness,
        "SETCOLOR": cmd_set_color,
        "SETPRESET": cmd_set_preset,
        "SETCT": cmd_set_ct,
        "SETMODE": cmd_set_mode,
        "SETSPEED": cmd_set_speed,
        "SETSCENE": cmd_set_scene,
        "SUNRISE": cmd_sunrise,
        "SUNSET": cmd_sunset,
        "SLEEP": cmd_sleep,
        "NOTIFY": cmd_notify,
        "SETMIC": cmd_set_mic,
        "SETMICSENS": cmd_set_mic_sens,
        "SETPINORDER": cmd_set_pin_order,
        "RESEND": cmd_resend,
        "QUERY": query,
    }
