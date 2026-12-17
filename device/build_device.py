"""Builds 'Booth Timer Display.amxd', a Max for Live audio effect that shows
the Booth Timer's readout. Audio passes straight through it.

    python3 build_device.py

The device listens on 127.0.0.1 for the OSC messages BoothTimer/display.py
sends (see FIELDS). Each click on its Pause button sends /booth/pause back.

.amxd layout (as read by Ableton's maxdevtools amxd_textconv.py): a run of
chunks, each a 4-byte ASCII tag, a 4-byte little-endian payload length, then
the payload. 'ampf' holds the device type ('aaaa' = audio effect), 'ptch'
holds the patcher JSON, null-terminated.
"""

import json
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from BoothTimer import config  # noqa: E402

OUTPUT = os.path.join(HERE, "Booth Timer Display.amxd")
WIDTH = 260
# Order matters: it sets route's outlets. Each is a /booth/<field> message.
FIELDS = ("session", "mascot", "goal", "today", "song", "state", "paused", "button")

_boxes = []
_lines = []


def box(maxclass, text, rect, inlets, outlets, outlettype=(), presentation=None, **attrs):
    box_id = "obj-%d" % (len(_boxes) + 1)
    b = {
        "id": box_id,
        "maxclass": maxclass,
        "numinlets": inlets,
        "numoutlets": outlets,
        "patching_rect": list(rect),
    }
    if outlets:
        b["outlettype"] = list(outlettype) or [""] * outlets
    if text is not None:
        b["text"] = text
    if presentation:
        b["presentation"] = 1
        b["presentation_rect"] = list(presentation)
    b.update(attrs)
    _boxes.append({"box": b})
    return box_id


def wire(source, outlet, dest, inlet):
    _lines.append({"patchline": {"source": [source, outlet], "destination": [dest, inlet]}})


def label(text, rect, presentation, size, color=None, **extra):
    attrs = {"fontsize": size, "fontname": "Arial Bold"}
    attrs.update(extra)
    if color:
        attrs["textcolor"] = color
    return box("comment", text, rect, 1, 0, presentation=presentation, **attrs)


def build_patcher(port):
    del _boxes[:]
    del _lines[:]
    # Audio in -> audio out, untouched.
    audio_in = box("newobj", "plugin~", (20, 20, 60, 22), 2, 2, ["signal", "signal"])
    audio_out = box("newobj", "plugout~", (20, 300, 60, 22), 2, 2, ["signal", "signal"])
    wire(audio_in, 0, audio_out, 0)
    wire(audio_in, 1, audio_out, 1)

    receive = box("newobj", "udpreceive %d" % port, (120, 20, 110, 22), 1, 1)
    route = box("newobj", "route " + " ".join("/booth/" + f for f in FIELDS),
                (120, 60, 520, 22), 1, len(FIELDS) + 1)
    wire(receive, 0, route, 0)

    grey = [0.55, 0.55, 0.55, 1.0]
    label("STUDIO TIME", (660, 20, 120, 18), (10, 8, 90, 16), 10, grey)
    displays = {
        "state": label("", (660, 50, 120, 18), (100, 8, 90, 16), 10, grey, textjustification=2),
        "mascot": label("(•_•)", (660, 80, 200, 28), (10, 26, WIDTH - 20, 28), 20),
        "session": label("--:--:--", (660, 110, 200, 36), (10, 54, WIDTH - 20, 36), 26),
        "goal": label("", (660, 150, 200, 18), (10, 92, WIDTH - 20, 18), 11),
        "today": label("waiting for timer", (660, 170, 200, 18), (10, 110, WIDTH - 20, 18), 11),
        "song": label("", (660, 190, 200, 18), (10, 128, WIDTH - 20, 18), 11, grey),
    }

    # Pause/Resume. Every click is a "flip" to the script, whatever the button
    # sends, so it works the same in toggle or button mode. The script sends
    # the real state back: /booth/paused 'set's the button without it sending,
    # and /booth/button sets its label ("Pause" or "Resume").
    button = box("live.text", "Pause", (900, 20, 60, 20), 1, 2, presentation=(WIDTH - 62, 6, 52, 18),
                 texton="Resume", mode=1, parameter_enable=0)
    to_script = box("newobj", "prepend /booth/pause", (900, 60, 130, 22), 1, 1)
    send = box("newobj", "udpsend 127.0.0.1 %d" % (port + 1), (900, 100, 150, 22), 1, 0)
    wire(button, 0, to_script, 0)
    wire(to_script, 0, send, 0)

    for outlet, field in enumerate(FIELDS):
        x = 120 + outlet * 76
        if field == "button":
            split = box("newobj", "t l l", (x, 120, 40, 22), 1, 2)
            wire(route, outlet, split, 0)
            for i, attr in enumerate(("text", "texton")):
                label_it = box("newobj", "prepend " + attr, (x + i * 90, 160, 85, 22), 1, 1)
                wire(split, i, label_it, 0)
                wire(label_it, 0, button, 0)
            continue
        prepend = box("newobj", "prepend set", (x, 120, 70, 22), 1, 1)
        wire(route, outlet, prepend, 0)
        wire(prepend, 0, button if field == "paused" else displays[field], 0)

    return {
        "patcher": {
            "fileversion": 1,
            "appversion": {"major": 8, "minor": 6, "revision": 2, "architecture": "x64", "modernui": 1},
            "classnamespace": "box",
            "rect": [80.0, 100.0, 760.0, 420.0],
            "openrect": [0.0, 0.0, 0.0, 169.0],
            "bglocked": 0,
            "openinpresentation": 1,
            "default_fontsize": 10.0,
            "default_fontface": 0,
            "default_fontname": "Arial Bold",
            "gridonopen": 1,
            "gridsize": [8.0, 8.0],
            "gridsnaponopen": 1,
            "objectsnaponopen": 1,
            "statusbarvisible": 2,
            "toolbarvisible": 1,
            "devicewidth": float(WIDTH),
            "description": "Shows Booth Timer studio time. Needs the BoothTimer control surface.",
            "digest": "",
            "tags": "",
            "style": "",
            "subpatcher_template": "",
            "boxes": _boxes,
            "lines": _lines,
            "dependency_cache": [],
            "latency": 0,
            "is_mpe": 0,
            "minimum_live_version": "",
            "minimum_max_version": "",
            "platform_compatibility": 0,
            "autosave": 0,
        }
    }


def chunk(tag, payload):
    return tag.encode("ascii") + struct.pack("<I", len(payload)) + payload


def amxd_bytes(patcher):
    body = json.dumps(patcher, indent="\t", ensure_ascii=False).encode("utf-8") + b"\n\0"
    return chunk("ampf", b"aaaa") + chunk("meta", struct.pack("<I", 7)) + chunk("ptch", body)


def main():
    data = amxd_bytes(build_patcher(config.DISPLAY_PORT))
    with open(OUTPUT, "wb") as f:
        f.write(data)
    print("Wrote %s (%d bytes)" % (OUTPUT, len(data)))


if __name__ == "__main__":
    main()
