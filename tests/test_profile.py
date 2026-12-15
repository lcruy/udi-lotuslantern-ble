"""The IoX profile (nodedefs, editors, NLS) must match the node classes exactly.

A mismatch does not crash anything -- the admin console just shows blank
names or drops commands -- so it is worth catching here.
"""

import os
import sys
import xml.etree.ElementTree as ET

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fake_udi  # noqa: E402

fake_udi.install()

from nodes import LotusController, LotusStrip  # noqa: E402

P = lambda *parts: os.path.join(ROOT, "profile", *parts)  # noqa: E731
NODEDEFS = ET.parse(P("nodedef", "nodedefs.xml")).getroot()
EDITORS = {e.get("id"): e for e in ET.parse(P("editor", "editors.xml")).getroot()}
NLS = "\n" + open(P("nls", "en_us.txt")).read()


def expand(subset):
    out = []
    for part in subset.split(","):
        if "-" in part:
            a, b = map(int, part.split("-"))
            out += range(a, b + 1)
        else:
            out.append(int(part))
    return out


def test_editors_used_and_defined():
    used = {x.get("editor") for x in NODEDEFS.iter() if x.get("editor")}
    assert used == set(EDITORS), (used ^ set(EDITORS))


def test_every_name_has_nls():
    for node in NODEDEFS:
        p = node.get("nls")
        for st in node.iter("st"):
            assert f"\nST-{p}-{st.get('id')}-NAME =" in NLS, st.get("id")
        for cmd in node.find("cmds").find("accepts"):
            assert f"\nCMD-{p}-{cmd.get('id')}-NAME =" in NLS, cmd.get("id")
            for prm in cmd.findall("p"):
                if prm.get("id"):
                    assert f"\nCMDP-{prm.get('id')}-NAME =" in NLS, prm.get("id")


def test_every_enum_value_has_a_label():
    for eid, editor in EDITORS.items():
        r = editor.find("range")
        if r.get("nls"):
            for i in expand(r.get("subset")):
                assert f"\n{r.get('nls')}-{i} =" in NLS, (eid, i)


def test_nodedefs_match_classes():
    for cls in (LotusController, LotusStrip):
        node = [n for n in NODEDEFS if n.get("id") == cls.id][0]
        accepts = {c.get("id") for c in node.find("cmds").find("accepts")}
        drivers = {s.get("id") for s in node.iter("st")}
        assert accepts == set(cls.commands), (cls.__name__, accepts ^ set(cls.commands))
        assert drivers == {d["driver"] for d in cls.drivers}, cls.__name__


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print("PASS", name)
            except Exception as exc:  # noqa: BLE001
                fails += 1
                print("FAIL", name, repr(exc))
    sys.exit(1 if fails else 0)
