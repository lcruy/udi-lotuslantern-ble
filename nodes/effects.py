"""Effects the eisy runs by streaming colour frames to the strip.

The strip's firmware has 29 built-in animations. Everything here is extra:
the node server works out a colour several times a second and sends it.
That means these effects need the eisy and an open Bluetooth link the whole
time they run (the phone app cannot connect meanwhile), and they stop if the
strip goes out of range.

Each effect is a small class whose ``frame()`` returns a colour. Nothing in
this module does I/O, so every effect can be tested without a strip.

Ideas from lotus-led-python's software modes (MIT, Alex Melan) -- pulse,
rainbow, wave, fire, meteor, comet, sunrise/sunset, sleep timer, flash --
re-implemented here for a long-running node server. Candle, aurora, ocean,
police, storm and two-colour fade are new.
"""

from __future__ import annotations

import colorsys
import math
import random
from typing import Dict, List, Optional, Tuple, Type

from lotus_led.protocol import cct_to_rgb

RGB = Tuple[int, int, int]


def _clamp01(x: float) -> float:
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


def hsv(h: float, s: float, v: float) -> RGB:
    r, g, b = colorsys.hsv_to_rgb(h % 1.0, _clamp01(s), _clamp01(v))
    return round(r * 255), round(g * 255), round(b * 255)


def scale(c: RGB, k: float) -> RGB:
    k = _clamp01(k)
    return tuple(round(v * k) for v in c)  # type: ignore[return-value]


def lerp(a: RGB, b: RGB, t: float) -> RGB:
    t = _clamp01(t)
    return tuple(round(x + (y - x) * t) for x, y in zip(a, b))  # type: ignore[return-value]


def speed_factor(speed: int) -> float:
    """Effect Speed 0-100 -> time multiplier. 50 is normal, 100 is 4x, 0 is 1/4."""
    return 2.0 ** ((max(0, min(100, int(speed))) - 50) / 25.0)


# ── looping effects ──────────────────────────────────────────────────────────

class Effect:
    """A looping effect. ``phase`` is seconds, already scaled by Effect Speed."""

    key = ""
    label = ""
    fps = 10.0

    def __init__(self, base: RGB = (255, 255, 255), color2: Optional[RGB] = None,
                 seed: Optional[int] = None):
        self.base = tuple(base)  # type: ignore[assignment]
        self.color2 = tuple(color2) if color2 else None
        self.rng = random.Random(seed)

    def frame(self, phase: float, dt: float) -> RGB:
        raise NotImplementedError


class Breathe(Effect):
    key, label = "breathe", "Breathe"
    period = 4.0

    def frame(self, phase, dt):
        k = math.sin(math.pi * phase / self.period) ** 2  # lingers at the ends like a breath
        return scale(self.base, 0.05 + 0.95 * k)


class Rainbow(Effect):
    key, label = "rainbow", "Smooth Rainbow"
    cycle = 12.0

    def frame(self, phase, dt):
        return hsv(phase / self.cycle, 1.0, 1.0)


class ColorWave(Effect):
    """Hue swaying a little either side of the strip's colour."""

    key, label = "wave", "Colour Wave"
    cycle, span = 6.0, 0.16

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        h, s, _ = colorsys.rgb_to_hsv(*(v / 255 for v in self.base))
        self.center = h if s > 0.2 else 0.6  # white/grey has no hue: use blue

    def frame(self, phase, dt):
        return hsv(self.center + math.sin(2 * math.pi * phase / self.cycle) * self.span / 2, 1.0, 1.0)


class Fireplace(Effect):
    key, label = "fire", "Fireplace"
    fps = 12.0
    ember, flame = (120, 18, 0), (255, 150, 30)

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.level = 0.5

    def frame(self, phase, dt):
        # Low-pass filtered noise: the flame gutters instead of strobing.
        self.level += (self.rng.random() - self.level) * min(1.0, 4.0 * dt)
        return lerp(self.ember, self.flame, self.level)


class Candle(Effect):
    key, label = "candle", "Candlelight"
    fps = 12.0
    warm = (255, 110, 18)

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.level, self.dip = 0.9, 0.0

    def frame(self, phase, dt):
        self.level += (0.8 + 0.2 * self.rng.random() - self.level) * min(1.0, 3.0 * dt)
        if self.dip <= 0 and self.rng.random() < 0.15 * dt:  # occasional draught
            self.dip = 0.35
        self.dip = max(0.0, self.dip - 0.6 * dt)
        return scale(self.warm, self.level - self.dip)


class Aurora(Effect):
    """Slow, non-repeating drift through greens, teals and violets."""

    key, label = "aurora", "Aurora"

    def frame(self, phase, dt):
        p = 2 * math.pi * phase
        hue = 0.40 + 0.11 * math.sin(p / 23.0) + 0.07 * math.sin(p / 7.3 + 1.0)
        val = 0.55 + 0.45 * (0.5 + 0.5 * math.sin(p / 11.0 + 2.0))
        sat = 0.85 + 0.15 * math.sin(p / 17.0)
        return hsv(hue, sat, val)


class Ocean(Effect):
    key, label = "ocean", "Ocean"

    def frame(self, phase, dt):
        p = 2 * math.pi * phase
        hue = 0.55 + 0.05 * math.sin(p / 9.0)
        val = 0.6 + 0.4 * (0.5 + 0.5 * math.sin(p / 5.0) * math.sin(p / 13.0 + 0.5))
        return hsv(hue, 0.9, val)


class Meteor(Effect):
    key, label = "meteor", "Meteor"
    period = 2.0

    def frame(self, phase, dt):
        return scale(self.base, math.exp(-4.0 * ((phase % self.period) / self.period)))


class Comet(Effect):
    key, label = "comet", "Comet"
    period = 3.0

    def frame(self, phase, dt):
        level = 0.25 + 0.75 * (1.0 - (phase % self.period) / self.period) ** 2
        if self.rng.random() < 0.4 * dt:  # sparkle
            level = 1.0
        return scale(self.base, level)


class Police(Effect):
    """Two red flashes, two blue flashes, repeat."""

    key, label = "police", "Police Lights"
    fps = 20.0
    RED, BLUE = (255, 0, 0), (0, 0, 255)

    def frame(self, phase, dt):
        slot = int((phase % 1.2) / 0.1)  # 12 slots of 100 ms
        if slot in (0, 2):
            return self.RED
        if slot in (6, 8):
            return self.BLUE
        return (0, 0, 0)


class Storm(Effect):
    key, label = "storm", "Storm"
    fps = 20.0
    sky = (8, 10, 40)

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.flash = 0.0

    def frame(self, phase, dt):
        if self.flash <= 0 and self.rng.random() < 0.25 * dt:
            self.flash = 1.0
        if self.flash > 0:
            out = lerp(self.sky, (230, 235, 255), self.flash if self.rng.random() > 0.3 else 0.2)
            self.flash = max(0.0, self.flash - 3.0 * dt)
            return out
        return self.sky


class TwoColor(Effect):
    """Fade back and forth between the strip's colour and a second one."""

    key, label = "twocolor", "Two-Colour Fade"
    cycle = 6.0

    def frame(self, phase, dt):
        other = self.color2 or tuple(255 - v for v in self.base)
        return lerp(self.base, other, 0.5 - 0.5 * math.cos(2 * math.pi * phase / self.cycle))


#: Effect index (GV4 / Set Effect) -> class. 0 is solid colour and 1-29 are
#: the firmware animations, so the eisy's own effects start at 30.
SOFTWARE_EFFECTS: Dict[int, Type[Effect]] = {
    30: Breathe, 31: Rainbow, 32: ColorWave, 33: Fireplace, 34: Candle, 35: Aurora,
    36: Ocean, 37: Meteor, 38: Comet, 39: Police, 40: Storm, 41: TwoColor,
}
EFFECT_BY_KEY: Dict[str, int] = {cls.key: idx for idx, cls in SOFTWARE_EFFECTS.items()}


# ── one-shot transitions ─────────────────────────────────────────────────────

class Transition:
    """Runs for ``duration`` seconds of real time and then ends.

    ``step(t)`` returns ``(rgb or None, brightness or None)``; None leaves
    that part alone. ``ends_off`` powers the strip off at the end.
    """

    index = 0
    label = ""
    fps = 1.0
    ends_off = False

    def __init__(self, duration: float):
        self.duration = max(1.0, float(duration))

    def step(self, t: float) -> Tuple[Optional[RGB], Optional[int]]:
        raise NotImplementedError


class Sunrise(Transition):
    """Deep red-orange at 1% up to 5000 K daylight at 100%."""

    index, label = 45, "Sunrise"

    def step(self, t):
        p = _clamp01(t / self.duration)
        return cct_to_rgb(1200 + int(p * 3800)), round(1 + 99 * p ** 0.7)


class Sunset(Transition):
    """From the current brightness down to a dim ember, then off."""

    index, label = 46, "Sunset"
    ends_off = True

    def __init__(self, duration: float, start_level: int = 100):
        super().__init__(duration)
        self.start_level = max(1, start_level)

    def step(self, t):
        p = _clamp01(t / self.duration)
        return cct_to_rgb(4000 - int(p * 2800)), max(1, round(self.start_level * (1 - p) ** 1.4))


class SleepTimer(Transition):
    """Keep the colour, dim to nothing, then off."""

    index, label = 47, "Sleep Timer"
    ends_off = True

    def __init__(self, duration: float, start_level: int = 100):
        super().__init__(duration)
        self.start_level = max(1, start_level)

    def step(self, t):
        p = _clamp01(t / self.duration)
        return None, max(1, round(self.start_level * (1 - p)))


class Notify(Transition):
    """Flash a colour ``count`` times; the strip then goes back to what it was."""

    index, label = 48, "Notify"
    fps = 8.0
    ON_SECONDS = 0.25

    def __init__(self, color: RGB, count: int):
        self.color = tuple(color)
        self.count = max(1, min(20, int(count)))
        super().__init__(self.count * 2 * self.ON_SECONDS)

    def step(self, t):
        on = int(t / self.ON_SECONDS) % 2 == 0
        return (self.color if on else (0, 0, 0)), 100


MIC_MODE_INDEX = 49  # GV4 while the strip's own microphone drives it


# ── scenes ───────────────────────────────────────────────────────────────────

#: Scene index -> (label, spec). A spec is what a user scene string parses to.
BUILTIN_SCENES: Dict[int, Tuple[str, dict]] = {
    1: ("Bright White", {"kelvin": 6000, "brightness": 100}),
    2: ("Daylight", {"kelvin": 5000, "brightness": 100}),
    3: ("Reading", {"kelvin": 4000, "brightness": 90}),
    4: ("Warm Evening", {"kelvin": 2700, "brightness": 60}),
    5: ("Movie", {"color": (255, 130, 50), "brightness": 25}),
    6: ("Focus", {"color": (210, 230, 255), "brightness": 100}),
    7: ("Night Light", {"color": (255, 70, 8), "brightness": 5}),
    8: ("Relax", {"firmware": "fade_purple", "speed": 20, "brightness": 55}),
    9: ("Chill", {"effect": "breathe", "color": (30, 80, 200), "speed": 35, "brightness": 60}),
    10: ("Romance", {"effect": "breathe", "color": (200, 20, 80), "speed": 40, "brightness": 45}),
    11: ("Party", {"firmware": "strobe_7_color", "speed": 85, "brightness": 100}),
    12: ("Gaming", {"effect": "rainbow", "speed": 70, "brightness": 100}),
    13: ("Fireplace", {"effect": "fire", "speed": 50, "brightness": 70}),
    14: ("Candlelight", {"effect": "candle", "speed": 50, "brightness": 40}),
    15: ("Aurora", {"effect": "aurora", "speed": 50, "brightness": 70}),
    16: ("Ocean", {"effect": "ocean", "speed": 45, "brightness": 60}),
    17: ("Christmas", {"effect": "twocolor", "color": (255, 0, 0), "color2": (0, 200, 0),
                       "speed": 40, "brightness": 80}),
    18: ("Halloween", {"effect": "twocolor", "color": (255, 80, 0), "color2": (120, 0, 200),
                       "speed": 40, "brightness": 80}),
}
USER_SCENE_FIRST = 21  # User Scene 1..8 are indexes 21..28
USER_SCENE_COUNT = 8

SCENE_KEYS = ("color", "color2", "kelvin", "brightness", "speed", "effect", "firmware")


def parse_color_text(text: str) -> RGB:
    t = text.strip().lstrip("#")
    if len(t) == 6:
        try:
            return int(t[0:2], 16), int(t[2:4], 16), int(t[4:6], 16)
        except ValueError:
            pass
    parts = t.replace(",", " ").split()
    if len(parts) == 3 and all(p.isdigit() and int(p) <= 255 for p in parts):
        return int(parts[0]), int(parts[1]), int(parts[2])
    raise ValueError(f"'{text}' is not a colour (use #RRGGBB or R,G,B)")


def parse_scene(text: str) -> dict:
    """Parse a user scene, e.g. ``effect=fire; brightness=70; speed=40``.

    Keys: color, color2 (#RRGGBB or R,G,B), kelvin (1500-9000),
    brightness (1-100), speed (0-100), effect (an eisy effect name) and
    firmware (a firmware animation name). Raises ValueError explaining what
    is wrong, because users type these by hand.
    """
    from lotus_led.protocol import hw_mode_from_name

    spec: dict = {}
    for part in text.replace("\n", ";").split(";"):
        if not part.strip():
            continue
        if "=" not in part:
            raise ValueError(f"'{part.strip()}' needs the form key=value")
        key, value = (s.strip() for s in part.split("=", 1))
        key = key.lower()
        if key not in SCENE_KEYS:
            raise ValueError(f"unknown key '{key}' -- use {', '.join(SCENE_KEYS)}")
        if key in ("color", "color2"):
            spec[key] = parse_color_text(value)
        elif key in ("kelvin", "brightness", "speed"):
            if not value.isdigit():
                raise ValueError(f"{key} must be a whole number")
            lo, hi = {"kelvin": (1500, 9000), "brightness": (1, 100), "speed": (0, 100)}[key]
            if not lo <= int(value) <= hi:
                raise ValueError(f"{key} must be {lo}-{hi}")
            spec[key] = int(value)
        elif key == "effect":
            if value.lower() not in EFFECT_BY_KEY:
                raise ValueError(f"unknown effect '{value}' -- use {', '.join(EFFECT_BY_KEY)}")
            spec[key] = value.lower()
        elif key == "firmware":
            if hw_mode_from_name(value) is None:
                raise ValueError(f"unknown firmware animation '{value}' (e.g. jump_7_color, fade_purple)")
            spec[key] = hw_mode_from_name(value).mode_name
    if not spec:
        raise ValueError("empty scene")
    if sum(k in spec for k in ("effect", "firmware", "kelvin")) > 1:
        raise ValueError("use only one of effect, firmware or kelvin")
    return spec


def effect_labels() -> List[Tuple[int, str]]:
    return [(i, cls.label) for i, cls in SOFTWARE_EFFECTS.items()]
