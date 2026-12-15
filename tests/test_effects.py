"""Effects, scenes and the new strip commands, offline."""

import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fake_udi  # noqa: E402

fake_udi.install()

from lotus_led.protocol import HWMode, MicEq, Pkt  # noqa: E402
from nodes import effects as fx  # noqa: E402
from test_nodeserver import FakeTransport, MAC, make_controller, wait_for  # noqa: E402

ADDR = "be6065123456"
COLOR_STREAM = 0x20  # trailer of Pkt.color_streaming


def strip_of(params=None):
    t = FakeTransport()
    poly, ctl = make_controller(params, transport=t)
    return t, ctl, poly.nodes[ADDR]


def frames_sent(t):
    return [bytes.fromhex(f) for _, fs in t.writes for f in fs]


# ── pure effect maths ────────────────────────────────────────────────────────

def test_every_effect_produces_valid_colours():
    for idx, cls in fx.SOFTWARE_EFFECTS.items():
        e = cls((255, 80, 0), (0, 0, 255), seed=1)
        for i in range(400):
            rgb = e.frame(i * 0.1, 0.1)
            assert len(rgb) == 3 and all(isinstance(v, int) and 0 <= v <= 255 for v in rgb), (cls, rgb)


def test_effects_actually_change():
    for idx, cls in fx.SOFTWARE_EFFECTS.items():
        e = cls((255, 80, 0), (0, 0, 255), seed=3)
        seen = {e.frame(i * 0.1, 0.1) for i in range(600)}
        assert len(seen) >= 3, cls.__name__  # Police really is just red, blue and off


def test_speed_factor():
    assert fx.speed_factor(50) == 1.0
    assert fx.speed_factor(100) == 4.0 and fx.speed_factor(0) == 0.25


def test_transitions_hit_their_end_points():
    sr = fx.Sunrise(600)
    assert sr.step(0)[1] == 1 and sr.step(600)[1] == 100
    ss = fx.Sunset(600, 80)
    assert ss.step(0)[1] == 80 and ss.step(600)[1] == 1 and ss.ends_off
    st = fx.SleepTimer(60, 50)
    assert st.step(0) == (None, 50) and st.step(60) == (None, 1)
    n = fx.Notify((255, 0, 0), 3)
    assert n.duration == 1.5 and n.step(0.1)[0] == (255, 0, 0) and n.step(0.3)[0] == (0, 0, 0)


def test_builtin_scenes_are_valid():
    from lotus_led.protocol import hw_mode_from_name
    for idx, (label, spec) in fx.BUILTIN_SCENES.items():
        assert 1 <= spec["brightness"] <= 100, label
        if "effect" in spec:
            assert spec["effect"] in fx.EFFECT_BY_KEY, label
        if "firmware" in spec:
            assert hw_mode_from_name(spec["firmware"]) is not None, label


def test_parse_scene():
    assert fx.parse_scene("effect=fire; brightness=70; speed=40") == {
        "effect": "fire", "brightness": 70, "speed": 40}
    assert fx.parse_scene("color=#FF8800;brightness=40")["color"] == (255, 136, 0)
    assert fx.parse_scene("color=10, 20, 30")["color"] == (10, 20, 30)
    assert fx.parse_scene("firmware=Jump 7 Color")["firmware"] == "jump_7_color"
    for bad, word in (("brightness=200", "1-100"), ("effect=disco", "unknown effect"),
                      ("colour=#fff000", "unknown key"), ("kelvin=3000; effect=fire", "only one"),
                      ("brightness", "key=value"), ("", "empty")):
        try:
            fx.parse_scene(bad)
            assert False, bad
        except ValueError as exc:
            assert word in str(exc), (bad, exc)


# ── strip commands ───────────────────────────────────────────────────────────

def test_software_effect_streams_and_stops_on_new_command():
    t, ctl, s = strip_of({"effect_fps": "20"})
    s.runCmd({"cmd": "SETMODE", "value": "35"})  # Aurora
    assert wait_for(lambda: sum(f[-2] == COLOR_STREAM for f in frames_sent(t)) >= 5)
    assert s.getDriver("GV4") == 35 and s._runner is not None and s._runner.running
    s.runCmd({"cmd": "SETPRESET", "value": "5"})
    assert wait_for(lambda: s.getDriver("GV4") == 0)
    n = len(t.writes)
    time.sleep(0.4)
    assert len(t.writes) == n, "effect kept streaming after a new colour"
    assert frames_sent(t)[-1] == bytes(Pkt.color(0, 0, 255))


def test_off_stops_effect_and_on_resumes_it():
    t, ctl, s = strip_of({"effect_fps": "20"})
    s.runCmd({"cmd": "SETMODE", "value": "31"})
    assert wait_for(lambda: s._runner is not None and s._runner.running)
    s.runCmd({"cmd": "DOF"})
    assert wait_for(lambda: s.getDriver("ST") == 0)
    assert s._runner is None
    s.runCmd({"cmd": "DON"})
    assert wait_for(lambda: s._runner is not None and s._runner.running)
    assert s.getDriver("GV4") == 31


def test_brightness_and_speed_do_not_stop_a_looping_effect():
    t, ctl, s = strip_of({"effect_fps": "20"})
    s.runCmd({"cmd": "SETMODE", "value": "30"})
    assert wait_for(lambda: s._runner is not None and s._runner.running)
    runner = s._runner
    s.runCmd({"cmd": "SETBRT", "value": "30"})
    s.runCmd({"cmd": "SETSPEED", "value": "90"})
    assert wait_for(lambda: s.getDriver("GV6") == 30 and s.getDriver("GV5") == 90)
    assert s._runner is runner and runner.running


def test_firmware_scene_and_effect_scene():
    t, ctl, s = strip_of()
    s.runCmd({"cmd": "SETSCENE", "value": "11"})  # Party: strobe_7_color
    assert wait_for(lambda: s.getDriver("GV8") == 11)
    assert frames_sent(t)[-1] == bytes(Pkt.hw_mode(HWMode.STROBE_7_COLOR))
    assert (s.getDriver("GV6"), s.getDriver("GV5")) == (100, 85)
    s.runCmd({"cmd": "SETSCENE", "value": "17"})  # Christmas: two-colour effect
    assert wait_for(lambda: s.getDriver("GV8") == 17 and s._runner is not None)
    assert s._runner.effect.color2 == (0, 200, 0) and s.rgb == (255, 0, 0)
    s.runCmd({"cmd": "SETCOLOR", "query": {"R.uom100": "1", "G.uom100": "2", "B.uom100": "3"}})
    assert wait_for(lambda: s.getDriver("GV8") == 0)


def test_user_scene_and_bad_user_scene():
    t, ctl, s = strip_of({"scene1": "kelvin=2700; brightness=33", "scene2": "effect=nope"})
    assert "scene2" in ctl.Notices
    s.runCmd({"cmd": "SETSCENE", "value": "21"})
    assert wait_for(lambda: s.getDriver("GV8") == 21 and s.getDriver("GV6") == 33)
    s.runCmd({"cmd": "SETSCENE", "value": "23"})  # scene3: not defined
    time.sleep(0.2)
    assert s.getDriver("GV8") == 21 and "scene3" in ctl.Notices


def test_sleep_timer_ends_off_with_brightness_restored():
    t, ctl, s = strip_of()
    s.runCmd({"cmd": "DON", "value": "60"})
    assert wait_for(lambda: s.getDriver("ST") == 60)
    from nodes import strip as strip_mod
    real = strip_mod.fx.SleepTimer
    strip_mod.fx.SleepTimer = lambda dur, lvl: real(1.0, lvl)  # 1 s instead of minutes
    try:
        s.runCmd({"cmd": "SLEEP", "value": "1"})
        assert wait_for(lambda: s.getDriver("GV4") == 47)
        assert wait_for(lambda: s.getDriver("ST") == 0, timeout=5)
    finally:
        strip_mod.fx.SleepTimer = real
    assert s.getDriver("GV6") == 60 and s.getDriver("GV4") == 0
    sent = frames_sent(t)
    assert sent[-1] == bytes(Pkt.brightness(60)) and sent[-2] == bytes(Pkt.power_off())


def test_notify_flashes_then_restores_effect():
    t, ctl, s = strip_of({"effect_fps": "20"})
    s.runCmd({"cmd": "SETMODE", "value": "33"})  # Fireplace
    assert wait_for(lambda: s._runner is not None and s._runner.running)
    s.runCmd({"cmd": "NOTIFY", "query": {"C.uom25": "0", "N.uom56": "2"}})
    assert wait_for(lambda: isinstance(getattr(s._runner, "effect", None), fx.Notify))
    assert wait_for(lambda: isinstance(getattr(s._runner, "effect", None), fx.Fireplace), timeout=5)
    assert s.getDriver("GV4") == 33
    reds = [f for f in frames_sent(t) if f == bytes(Pkt.color_streaming(255, 0, 0))]
    assert len(reds) >= 2


def test_mic_on_and_off():
    t, ctl, s = strip_of()
    s.runCmd({"cmd": "SETMICSENS", "value": "40"})
    s.runCmd({"cmd": "SETMIC", "value": "4"})
    assert wait_for(lambda: s.getDriver("GV9") == 4 and s.getDriver("GV4") == fx.MIC_MODE_INDEX)
    sent = frames_sent(t)
    assert sent[-3:] == [bytes(Pkt.mic_eq(MicEq.DISCO)), bytes(Pkt.mic_sensitivity(40)),
                         bytes(Pkt.mic_enabled(True))]
    s.runCmd({"cmd": "SETPRESET", "value": "0"})  # a colour hands control back
    assert wait_for(lambda: s.getDriver("GV9") == 0)
    assert bytes(Pkt.mic_enabled(False)) in frames_sent(t)[-3:]


def test_pin_order():
    t, ctl, s = strip_of()
    s.runCmd({"cmd": "SETPINORDER", "value": "2"})  # GRB
    assert wait_for(lambda: t.writes and t.writes[-1][1] == [Pkt.pin_order(2, 1, 3).hex()])


def test_effect_stops_after_repeated_failures():
    t, ctl, s = strip_of({"effect_fps": "20"})
    s.runCmd({"cmd": "SETMODE", "value": "31"})
    assert wait_for(lambda: s._runner is not None and s._runner.running)
    t.fail = True
    assert wait_for(lambda: s.getDriver("GV7") == 2, timeout=6)
    assert wait_for(lambda: not s._runner._thread.is_alive(), timeout=3)


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print("PASS", name)
            except Exception as exc:  # noqa: BLE001
                fails += 1
                import traceback
                print("FAIL", name, repr(exc))
                traceback.print_exc()
    sys.exit(1 if fails else 0)
