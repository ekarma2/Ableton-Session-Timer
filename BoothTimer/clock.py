"""Activity timing with no Live dependencies, so it can be tested outside Live.

`now` arguments are monotonic seconds (time.monotonic); `wall` arguments are
epoch seconds (time.time), used only for the timestamps written to records.
"""

import uuid
from datetime import datetime


def local_iso(wall):
    return datetime.fromtimestamp(wall).astimezone().isoformat(timespec="seconds")


def local_date(wall):
    return datetime.fromtimestamp(wall).strftime("%Y-%m-%d")


def format_duration(seconds):
    minutes = int(seconds // 60)
    hours, minutes = divmod(minutes, 60)
    return "%dh %02dm" % (hours, minutes) if hours else "%dm" % minutes


def parse_set_name(title):
    """Live's window title -> set name, or None if it isn't Live's main window.

    Windows: 'My Song [My Song Project] - Ableton Live 12 Suite'
    Mac:     'My Song [My Song Project]' (no app name in the title bar)
    """
    if not title:
        return None
    cut = title.rfind(" - Ableton Live")
    if cut >= 0:
        name = title[:cut].strip()
    elif title.rstrip().endswith("]"):
        name = title.strip()
    else:
        return None  # a plugin window, or a title we don't recognise
    if name.endswith("]"):
        bracket = name.rfind(" [")
        if bracket >= 0:
            name = name[:bracket]
    name = name.strip().rstrip("*").strip()
    return name or None


class ActivityClock(object):
    """Counts active seconds and groups them into sessions.

    You're active while your last interaction is within idle_after, or within
    play_grace if the transport is playing. A session closes once you've been
    idle for session_gap, or when the set changes.
    """

    def __init__(self, idle_after, play_grace, session_gap, min_session, max_step=1.0):
        self.idle_after = idle_after
        self.play_grace = max(play_grace, idle_after)
        self.session_gap = session_gap
        self.min_session = min_session
        # A stall longer than this (Live frozen, laptop asleep) isn't counted.
        self.max_step = max_step
        self.last_interaction = None
        self.session = None
        self.active = False
        self.paused = False  # the device's Pause button
        self._last_tick = None

    def interact(self, now):
        self.last_interaction = now

    def set_paused(self, paused, now):
        self.paused = paused
        if not paused:
            self.interact(now)  # Resume counts as a touch: count from now

    def _is_active(self, now, playing):
        if self.paused or self.last_interaction is None:
            return False
        since = now - self.last_interaction
        return since <= self.idle_after or (playing and since <= self.play_grace)

    def tick(self, now, wall, playing, set_name=None):
        """Advance the clock. Returns a finished session record, or None."""
        dt = 0.0 if self._last_tick is None else min(max(now - self._last_tick, 0.0), self.max_step)
        self._last_tick = now
        finished = None

        if self.session is not None and set_name and self.session["set"] != set_name:
            if self.session["set"] in (None, "Untitled"):
                self.session["set"] = set_name  # first save of a new set
            else:
                finished = self.finish()

        self.active = self._is_active(now, playing)
        if self.active:
            if self.session is None:
                self.session = {
                    "id": uuid.uuid4().hex,
                    "set": set_name,
                    "start": wall,
                    "end": wall,
                    "active": 0.0,
                }
            self.session["active"] += dt
            self.session["end"] = wall
        elif self.session is not None and now - self.last_interaction > self.session_gap:
            finished = self.finish()
        return finished

    def finish(self):
        """Close the current session. Returns its record if it's long enough."""
        session, self.session = self.session, None
        if session is None or session["active"] < self.min_session:
            return None
        return self.record(session)

    def snapshot(self):
        return self.record(self.session) if self.session is not None else None

    @staticmethod
    def record(session):
        return {
            "id": session["id"],
            "source": "ableton",
            "set": session["set"] or "Untitled",
            "date": local_date(session["start"]),
            "start": local_iso(session["start"]),
            "end": local_iso(session["end"]),
            "activeSeconds": int(round(session["active"])),
            "wallSeconds": int(round(session["end"] - session["start"])),
        }


class ChattyFilter(object):
    """Ignores a source that has changed nonstop for longer than max_run.

    A hand on a knob stops within seconds; an LFO mapped to a parameter never
    does. A source counts again once it has been quiet for `gap` seconds.
    """

    def __init__(self, max_run=30.0, gap=1.5):
        self.max_run = max_run
        self.gap = gap
        self._runs = {}

    def allow(self, key, now):
        start, last = self._runs.get(key, (now, now))
        if now - last > self.gap:
            start = now
        self._runs[key] = (start, now)
        return now - start <= self.max_run
