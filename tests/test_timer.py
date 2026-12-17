"""Run from the ableton folder:  python -m unittest discover tests"""

import json
import os
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from BoothTimer.clock import ActivityClock, ChattyFilter, format_duration, parse_set_name  # noqa: E402
from BoothTimer.display import decode_osc, osc_message  # noqa: E402
from BoothTimer.mascot import goal_bar, mascot_frame, streak_days  # noqa: E402
from BoothTimer.store import SessionStore  # noqa: E402


def run(clock, start, seconds, playing=False, set_name=None, step=0.1):
    """Tick the clock every `step` seconds; returns (end time, finished records)."""
    finished = []
    t = start
    for _ in range(int(round(seconds / step))):
        t += step
        record = clock.tick(t, 1_700_000_000 + t, playing, set_name)
        if record:
            finished.append(record)
    return t, finished


class ClockTest(unittest.TestCase):
    def make(self):
        return ActivityClock(idle_after=120, play_grace=300, session_gap=1800, min_session=60)

    def test_nothing_counts_before_any_interaction(self):
        clock = self.make()
        run(clock, 0, 60)
        self.assertIsNone(clock.session)

    def test_stops_counting_after_idle_threshold(self):
        clock = self.make()
        clock.interact(0)
        run(clock, 0, 600)
        self.assertAlmostEqual(clock.session["active"], 120, delta=0.2)
        self.assertFalse(clock.active)

    def test_playback_extends_the_grace(self):
        clock = self.make()
        clock.interact(0)
        run(clock, 0, 600, playing=True)
        self.assertAlmostEqual(clock.session["active"], 300, delta=0.2)

    def test_resuming_within_gap_continues_the_session(self):
        clock = self.make()
        clock.interact(0)
        t, _ = run(clock, 0, 1000)
        clock.interact(t)
        t, finished = run(clock, t, 30)
        self.assertEqual(finished, [])
        self.assertAlmostEqual(clock.session["active"], 150, delta=0.3)

    def test_long_idle_closes_the_session(self):
        clock = self.make()
        clock.interact(0)
        _, finished = run(clock, 0, 2000, step=1.0)
        self.assertEqual(len(finished), 1)
        self.assertAlmostEqual(finished[0]["activeSeconds"], 120, delta=1)
        self.assertIsNone(clock.session)

    def test_short_sessions_are_dropped(self):
        clock = self.make()
        clock.interact(0)
        run(clock, 0, 30)
        self.assertIsNone(clock.finish())

    def test_a_stall_is_not_counted(self):
        clock = self.make()
        clock.interact(0)
        clock.tick(0, 0, False)
        clock.interact(100)
        clock.tick(100, 100, False)  # 100 s gap between ticks: Live was frozen
        self.assertLessEqual(clock.session["active"], 1.0)

    def test_switching_sets_splits_the_session(self):
        clock = self.make()
        clock.interact(0)
        t, _ = run(clock, 0, 90, set_name="Song A")
        clock.interact(t)
        _, finished = run(clock, t, 90, set_name="Song B")
        self.assertEqual([r["set"] for r in finished], ["Song A"])
        self.assertEqual(clock.session["set"], "Song B")

    def test_saving_an_untitled_set_keeps_the_session(self):
        clock = self.make()
        clock.interact(0)
        t, _ = run(clock, 0, 90, set_name="Untitled")
        _, finished = run(clock, t, 10, set_name="New Beat")
        self.assertEqual(finished, [])
        self.assertEqual(clock.session["set"], "New Beat")

    def test_record_shape(self):
        clock = self.make()
        clock.interact(0)
        run(clock, 0, 100, set_name="Song A")
        record = clock.finish()
        self.assertEqual(set(record), {"id", "source", "set", "date", "start", "end", "activeSeconds", "wallSeconds"})
        self.assertEqual(record["activeSeconds"], 100)
        self.assertRegex(record["date"], r"^\d{4}-\d{2}-\d{2}$")


class MascotTest(unittest.TestCase):
    def test_faces(self):
        self.assertIn("z", mascot_frame(False, False, False, False, 0, 1.0))  # asleep when idle
        self.assertIn("旦", mascot_frame(True, True, True, False, 0, 1.0))  # break beats everything
        self.assertEqual(mascot_frame(True, False, False, False, 0, 1.0), "(•_•)")
        self.assertEqual(mascot_frame(True, False, False, False, 0, 5.1), "(-_-)")  # blink
        self.assertIn("★", mascot_frame(True, True, False, True, 0, 1.0))  # goal hit

    def test_goal_bar(self):
        self.assertEqual(goal_bar(0, 0), "")
        self.assertEqual(goal_bar(100 * 60, 180), "▰▰▰▰▰▱▱▱▱▱  1h 40m / 3h 00m")
        self.assertTrue(goal_bar(4 * 3600, 180).endswith("goal hit ✓"))

    def test_streak(self):
        days = {"2026-12-10": 600, "2026-12-11": 600, "2026-12-12": 600}
        self.assertEqual(streak_days(days, "2026-12-12"), 3)
        self.assertEqual(streak_days(days, "2026-12-13"), 3)  # not broken until today ends
        self.assertEqual(streak_days(days, "2026-12-14"), 0)
        self.assertEqual(streak_days({"2026-12-12": 30}, "2026-12-12"), 0)  # under a minute

    def test_osc_round_trip(self):
        self.assertEqual(decode_osc(osc_message("/booth/pause", 1)), ("/booth/pause", [1]))
        self.assertEqual(decode_osc(osc_message("/booth/x", "ヽ(•‿•) ♪")), ("/booth/x", ["ヽ(•‿•) ♪"]))
        with self.assertRaises(ValueError):
            decode_osc(b"/booth")


class EncodingTest(unittest.TestCase):
    def test_every_script_file_is_utf8(self):
        # Live reads scripts as UTF-8; a file saved in another encoding won't load.
        import glob

        for path in glob.glob(os.path.join(os.path.dirname(HERE), "**", "*.py"), recursive=True):
            with open(path, "rb") as f:
                f.read().decode("utf-8")


class HelpersTest(unittest.TestCase):
    def test_parse_set_name(self):
        self.assertEqual(parse_set_name("My Song [My Song Project] - Ableton Live 12 Suite"), "My Song")
        self.assertEqual(parse_set_name("My Song* [Proj] - Ableton Live 12 Suite"), "My Song")
        self.assertEqual(parse_set_name("Untitled - Ableton Live 12 Suite"), "Untitled")
        self.assertEqual(parse_set_name("My Song [My Song Project]"), "My Song")  # Mac
        self.assertEqual(parse_set_name("My Song* [My Song Project]"), "My Song")
        self.assertIsNone(parse_set_name("Serum"))  # a plugin window
        self.assertIsNone(parse_set_name("Serum/1-Serum"))
        self.assertIsNone(parse_set_name(""))

    def test_format_duration(self):
        self.assertEqual(format_duration(59), "0m")
        self.assertEqual(format_duration(42 * 60), "42m")
        self.assertEqual(format_duration(3900), "1h 05m")

    def test_chatty_filter_mutes_an_lfo_but_not_a_hand(self):
        f = ChattyFilter(max_run=30, gap=1.5)
        lfo = [f.allow("lfo", t / 10) for t in range(0, 600)]  # 60 s nonstop
        self.assertTrue(lfo[0])
        self.assertFalse(lfo[-1])
        self.assertTrue(f.allow("lfo", 70))  # after a pause it counts again
        self.assertTrue(all(f.allow("knob", t / 10) for t in range(0, 50)))


class StoreTest(unittest.TestCase):
    def test_append_total_and_crash_recovery(self):
        with tempfile.TemporaryDirectory() as d:
            store = SessionStore(d)
            store.append({"date": "2026-12-13", "activeSeconds": 600})
            store.checkpoint({"date": "2026-12-13", "activeSeconds": 300})
            # Next start: the checkpoint is saved as a session.
            self.assertEqual(SessionStore(d).recover(60)["activeSeconds"], 300)
            self.assertEqual(store.total_for("2026-12-13"), 900)
            self.assertFalse(os.path.exists(store.current_path))
            with open(store.sessions_path, "a") as f:
                f.write('{"date": "2026-12-13", "activ')  # torn line
            self.assertEqual(store.total_for("2026-12-13"), 900)


# ---- a stand-in for Live, to run surface.py ---------------------------------


class Obj(object):
    """A Live object: attributes, plus add_/remove_/_has_listener for anything."""

    def __init__(self, **attrs):
        self.__dict__["_listeners"] = {}
        self.__dict__.update(attrs)

    def __getattr__(self, name):
        listeners = self.__dict__["_listeners"]
        if name.startswith("add_") and name.endswith("_listener"):
            return lambda cb: listeners.setdefault(name[4:-9], []).append(cb)
        if name.startswith("remove_") and name.endswith("_listener"):
            return lambda cb: listeners[name[7:-9]].remove(cb)
        if name.endswith("_has_listener"):
            return lambda cb: cb in listeners.get(name[:-13], [])
        raise AttributeError(name)

    def fire(self, prop):
        for cb in list(self._listeners.get(prop, [])):
            cb()

    def count(self):
        return sum(len(v) for v in self._listeners.values())


def param(automation_state=0):
    return Obj(value=0.5, automation_state=automation_state)


def track(armed=False, params=3):
    mixer = Obj(volume=param(), panning=param(), sends=[param()])
    device = Obj(parameters=[param() for _ in range(params)])
    return Obj(
        mixer_device=mixer, devices=[device], can_be_armed=True, arm=armed,
        has_midi_input=True, input_meter_level=0.0, view=Obj(selected_device=None),
    )


class FakeTime(object):
    def __init__(self):
        self.now = 1000.0

    def monotonic(self):
        return self.now

    def time(self):
        return 1_700_000_000 + self.now


class FakeOS(object):
    def __init__(self, clock, front_title):
        self.clock = clock
        self.title = front_title
        self.last_input = -1e9
        self.broken = False

    def touch(self):
        self.last_input = self.clock.now

    def seconds_since_input(self):
        if self.broken:
            raise OSError("boom")
        return self.clock.now - self.last_input

    def front_title(self):
        if self.broken:
            raise OSError("boom")
        return self.title


class SurfaceTest(unittest.TestCase):
    def setUp(self):
        self.messages = []
        messages = self.messages

        class ControlSurface(object):
            def __init__(self, c_instance):
                pass

            def update_display(self):
                pass

            def disconnect(self):
                pass

            def show_message(self, text):
                messages.append(text)

            def log_message(self, text):
                pass

        framework = types.ModuleType("_Framework")
        cs = types.ModuleType("_Framework.ControlSurface")
        cs.ControlSurface = ControlSurface
        sys.modules["_Framework"] = framework
        sys.modules["_Framework.ControlSurface"] = cs

        from BoothTimer import config, surface

        # Fixed values, so editing config.py never breaks the tests.
        self.saved_config = dict(vars(config))
        self.addCleanup(lambda: vars(config).update(self.saved_config))
        config.IDLE_AFTER_SECONDS = 120
        config.PLAYBACK_GRACE_SECONDS = 300
        config.SESSION_GAP_SECONDS = 1800
        config.MIN_SESSION_SECONDS = 60
        config.DAILY_GOAL_MINUTES = 180
        config.SHOW_STATUS = True
        config.STATUS_EVERY_SECONDS = 60

        self.tmp = tempfile.TemporaryDirectory()
        config.DATA_DIR = self.tmp.name
        config.USE_OS_INPUT = False
        import socket
        self.display = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.display.bind(("127.0.0.1", 0))
        self.display.settimeout(1.0)
        config.DISPLAY_PORT = self.display.getsockname()[1]
        self.time = FakeTime()
        surface.time = self.time

        self.tracks = [track(armed=True), track(), track()]
        self.song = Obj(
            is_playing=False, current_song_time=0.0, tracks=self.tracks, return_tracks=[track()], master_track=track(),
            view=Obj(selected_track=self.tracks[0], detail_clip=Obj(name="clip")),
        )
        app = Obj(view=Obj())
        surface.BoothTimer.song = lambda s: self.song
        surface.BoothTimer.application = lambda s: app
        surface.BoothTimer.show_message = lambda s, text: messages.append(text)
        self.surface = surface.BoothTimer(None)

    def tearDown(self):
        for link in (self.surface._display, self.surface._control):
            if link is not None:
                link.close()
        self.display.close()
        self.tmp.cleanup()

    def readout(self):
        """Latest value of each /booth/* message the device would have received."""
        latest = {}
        self.display.settimeout(0.05)
        try:
            while True:
                address, args = decode_osc(self.display.recv(1024))
                latest[address] = args[0]
        except OSError:
            pass
        return latest

    def advance(self, seconds):
        for _ in range(int(seconds * 10)):
            self.time.now += 0.1
            self.surface.update_display()

    def sessions(self):
        with open(os.path.join(self.tmp.name, "sessions.jsonl")) as f:
            return [json.loads(line) for line in f]

    def test_counts_active_time_and_saves_on_exit(self):
        self.advance(300)  # opening counts as 2 min, then idle
        self.assertIn("Booth timer: paused (idle)", self.messages)
        self.song.fire("tempo")  # back to work
        self.advance(60)
        self.tracks[0].devices[0].parameters[0].fire("value")  # knob on a controller
        self.advance(60)
        self.surface.disconnect()
        [record] = self.sessions()
        self.assertAlmostEqual(record["activeSeconds"], 120 + 60 + 60, delta=1)
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "current.json")))

    def test_automation_playback_is_not_activity(self):
        self.song.is_playing = True
        automated = self.tracks[0].mixer_device.volume
        automated.automation_state = 1
        self.advance(60)
        for _ in range(20):
            self.advance(30)
            automated.fire("value")
        self.assertFalse(self.surface._clock.active)  # idle after the 5-min playback grace

    def test_armed_track_notes_count(self):
        self.advance(200)
        self.assertFalse(self.surface._clock.active)
        t = self.tracks[0]
        t.input_meter_level = 0.8
        t.fire("input_meter_level")
        self.advance(1)
        self.assertTrue(self.surface._clock.active)

    def test_selecting_a_track_rewatches_its_devices(self):
        new = self.tracks[1]
        self.assertEqual(new.devices[0].parameters[0].count(), 0)
        self.song.view.selected_track = new
        self.song.view.fire("selected_track")
        self.advance(0.1)
        self.assertEqual(new.devices[0].parameters[0].count(), 1)
        self.assertEqual(self.tracks[0].devices[0].parameters[0].count(), 0)

    def test_checkpoint_while_working(self):
        self.advance(31)
        with open(os.path.join(self.tmp.name, "current.json")) as f:
            self.assertGreater(json.load(f)["activeSeconds"], 0)

    def use_os(self, front_title="Night Drive [Night Drive Project]"):
        fake = FakeOS(self.time, front_title)
        self.surface._os = fake
        return fake

    def test_input_while_live_is_in_front_counts(self):
        fake = self.use_os()
        self.advance(200)
        self.assertFalse(self.surface._clock.active)
        fake.touch()
        self.advance(2)
        self.assertTrue(self.surface._clock.active)
        self.assertEqual(self.surface._set_name, "Night Drive")

    def test_input_in_another_app_does_not_count(self):
        fake = self.use_os(front_title=None)
        self.advance(200)
        fake.touch()
        self.advance(2)
        self.assertFalse(self.surface._clock.active)

    def test_a_broken_os_check_switches_off_and_timing_continues(self):
        fake = self.use_os()
        fake.broken = True
        self.advance(5)
        self.assertIsNone(self.surface._os)
        self.song.fire("tempo")
        self.advance(1)
        self.assertTrue(self.surface._clock.active)

    def test_time_readout_waits_until_hands_are_still(self):
        fake = self.use_os()
        for _ in range(100):  # 100 s of constant mouse movement
            fake.touch()
            self.advance(1)
        self.assertFalse(any(m.startswith("Studio time") for m in self.messages))
        self.advance(5)  # let go of the mouse
        self.assertTrue(any(m.startswith("Studio time") for m in self.messages))

    def test_device_gets_a_ticking_readout(self):
        self.advance(65)
        shown = self.readout()
        self.assertEqual(shown["/booth/session"], "0:01:04")
        self.assertEqual(shown["/booth/today"], "Today 1m  ·  1-day streak")
        self.assertEqual(shown["/booth/state"], "running")
        self.assertEqual(shown["/booth/paused"], 0)
        self.assertIn("(", shown["/booth/mascot"])
        self.advance(200)
        self.assertEqual(self.readout()["/booth/state"], "paused")

    def test_today_includes_sessions_saved_earlier(self):
        from BoothTimer.clock import local_date

        store = SessionStore(self.tmp.name)
        store.append({"date": local_date(self.time.time()), "activeSeconds": 3600})
        self.surface._days, self.surface._sets = store.history()  # as if saved before Live started
        self.advance(65)
        self.assertTrue(self.readout()["/booth/today"].startswith("Today 1h 01m"))

    def click_pause(self, *values):
        """One click on the device's button; values are what the button sends."""
        import socket

        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        for value in values:
            s.sendto(osc_message("/booth/pause", value), ("127.0.0.1", self.display.getsockname()[1] + 1))
        s.close()
        self.advance(0.2)

    def check_pause_cycle(self, first_click, second_click):
        self.advance(30)
        self.click_pause(*first_click)
        self.advance(60)
        shown = self.readout()
        self.assertEqual(shown["/booth/state"], "on a break")
        self.assertEqual(shown["/booth/paused"], 1)
        self.assertEqual(shown["/booth/button"], "Resume")
        self.assertIn("旦", shown["/booth/mascot"])
        self.tracks[0].mixer_device.volume.fire("value")  # working while paused doesn't count
        self.advance(30)
        self.assertAlmostEqual(self.surface._clock.session["active"], 30, delta=0.5)
        self.click_pause(*second_click)
        self.advance(10)
        self.assertAlmostEqual(self.surface._clock.session["active"], 40, delta=0.7)
        shown = self.readout()
        self.assertEqual(shown["/booth/state"], "running")
        self.assertEqual(shown["/booth/button"], "Pause")

    def test_pause_and_resume_with_a_toggle_button(self):
        self.check_pause_cycle([1], [0])

    def test_pause_and_resume_with_a_button_that_always_sends_1(self):
        self.check_pause_cycle([1], [1])  # the bug: Resume used to send 1 again

    def test_press_and_release_count_as_one_click(self):
        self.check_pause_cycle([1, 0], [1, 0])

    def test_song_total_includes_earlier_sessions_on_this_set(self):
        SessionStore(self.tmp.name).append({"date": "2026-01-01", "set": "Night Drive", "activeSeconds": 7200})
        self.surface._days, self.surface._sets = self.surface._store.history()
        self.surface._set_name = "Night Drive"
        self.advance(65)
        self.assertEqual(self.readout()["/booth/song"], "Night Drive  ·  2h 01m")

    def test_mascot_bobs_on_the_beat(self):
        self.song.is_playing = True
        faces = []
        for beat in range(4):
            self.song.current_song_time = float(beat)
            self.advance(0.2)
            faces.append(self.surface._last_mascot)
        self.assertEqual(faces[0], faces[2])
        self.assertNotEqual(faces[0], faces[1])

    def test_disconnect_removes_every_listener(self):
        self.surface.disconnect()
        for obj in [self.song, self.song.view] + self.tracks:
            self.assertEqual(obj.count(), 0)


class WindowsProbeTest(unittest.TestCase):
    @unittest.skipUnless(sys.platform.startswith("win"), "Windows only")
    def test_probe_reads_input_and_foreground(self):  # the Mac path can only be checked on a Mac
        from BoothTimer import osactivity

        probe = osactivity.probe()
        self.assertIsNotNone(probe)
        age = probe.seconds_since_input()
        self.assertGreaterEqual(age, 0)
        self.assertLess(age, 49 * 86400)
        probe.front_title()  # None here: the front window isn't this process


class DeviceTest(unittest.TestCase):
    """The display device, parsed the way Ableton's maxdevtools reads .amxd files."""

    def setUp(self):
        import struct

        sys.path.insert(0, os.path.join(os.path.dirname(HERE), "device"))
        import build_device

        self.data = build_device.amxd_bytes(build_device.build_patcher(9178))
        self.chunks = {}
        i = 0
        while i + 8 <= len(self.data):
            tag = self.data[i:i + 4].decode("ascii")
            size = struct.unpack("<I", self.data[i + 4:i + 8])[0]
            self.chunks[tag] = self.data[i + 8:i + 8 + size]
            i += 8 + size
        self.assertEqual(i, len(self.data))
        ptch = self.chunks["ptch"]
        self.assertEqual(ptch[-1], 0)
        self.patcher = json.loads(ptch[:-1].decode("utf-8"))["patcher"]
        self.boxes = {b["box"]["id"]: b["box"] for b in self.patcher["boxes"]}

    def test_is_an_audio_effect(self):
        self.assertEqual(self.chunks["ampf"], b"aaaa")

    def test_every_cord_connects_real_ports(self):
        for line in self.patcher["lines"]:
            (src, outlet), (dst, inlet) = line["patchline"]["source"], line["patchline"]["destination"]
            self.assertLess(outlet, self.boxes[src]["numoutlets"])
            self.assertLess(inlet, self.boxes[dst]["numinlets"])

    def test_audio_passes_straight_through(self):
        by_text = {b.get("text"): i for i, b in self.boxes.items()}
        cords = {(tuple(l["patchline"]["source"]), tuple(l["patchline"]["destination"])) for l in self.patcher["lines"]}
        for ch in (0, 1):
            self.assertIn(((by_text["plugin~"], ch), (by_text["plugout~"], ch)), cords)

    def test_script_sets_the_button_label(self):
        by_text = {b.get("text"): i for i, b in self.boxes.items()}
        cords = {(tuple(l["patchline"]["source"]), tuple(l["patchline"]["destination"])) for l in self.patcher["lines"]}
        for attr in ("prepend text", "prepend texton"):
            self.assertIn(((by_text[attr], 0), (by_text["Pause"], 0)), cords)

    def test_pause_button_talks_to_the_script(self):
        by_text = {b.get("text"): i for i, b in self.boxes.items()}
        cords = {(tuple(l["patchline"]["source"]), tuple(l["patchline"]["destination"])) for l in self.patcher["lines"]}
        self.assertIn(((by_text["Pause"], 0), (by_text["prepend /booth/pause"], 0)), cords)
        self.assertIn(((by_text["prepend /booth/pause"], 0), (by_text["udpsend 127.0.0.1 9179"], 0)), cords)
        self.assertEqual(self.boxes[by_text["Pause"]]["mode"], 1)  # toggle

    def test_route_has_an_outlet_per_field(self):
        route = next(b for b in self.boxes.values() if b.get("text", "").startswith("route"))
        self.assertEqual(route["numoutlets"], len(route["text"].split()))  # fields + unmatched

    def test_listens_on_the_scripts_port(self):
        texts = [b.get("text", "") for b in self.boxes.values()]
        self.assertIn("udpreceive 9178", texts)
        with open(os.path.join(os.path.dirname(HERE), "BoothTimer", "config.py")) as f:
            self.assertIn("DISPLAY_PORT = 9178", f.read())

    def test_built_file_is_current(self):
        with open(os.path.join(os.path.dirname(HERE), "device", "Booth Timer Display.amxd"), "rb") as f:
            self.assertEqual(f.read(), self.data, "run device/build_device.py")


if __name__ == "__main__":
    unittest.main()
