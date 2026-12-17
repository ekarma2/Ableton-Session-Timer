"""The control surface Live runs. It turns things you do in Live into
'interactions' for the ActivityClock, and saves sessions as they finish.

Activity signals:
  - Windows keyboard/mouse input while Live (or a plugin window) is in front
  - Live events: transport, tempo, selection, track/clip/device edits
  - parameter moves on mixers and the selected track's devices, which catches
    MIDI-controller tweaks (automation playback and nonstop LFO moves ignored)
  - notes/signal arriving on armed tracks
"""

import time
from functools import partial

from _Framework.ControlSurface import ControlSurface

from . import config, osactivity
from .display import ControlReceiver, DisplaySender, clock_text
from .mascot import goal_bar, mascot_frame, streak_days
from .clock import ActivityClock, ChattyFilter, format_duration, local_date, parse_set_name
from .store import SessionStore, default_data_dir

AUTOMATION_PLAYING = 1  # DeviceParameter.automation_state: automated, not overridden
OS_POLL_SECONDS = 1.0
STILL_SECONDS = 3.0
CLICK_DEBOUNCE_SECONDS = 0.3

SONG_EVENTS = (
    "is_playing", "record_mode", "session_record", "arrangement_overdub", "tempo",
    "metronome", "loop", "loop_start", "loop_length", "signature_numerator",
    "signature_denominator", "cue_points", "scenes", "groove_amount",
)
SONG_VIEW_EVENTS = ("selected_scene", "selected_parameter", "draw_mode", "follow_song", "selected_chain")
APP_VIEW_EVENTS = ("focused_document_view", "browse_mode")
TRACK_EVENTS = ("name", "mute", "solo", "color", "is_folded", "fold_state")
CLIP_EVENTS = (
    "notes", "name", "color", "looping", "loop_start", "loop_end", "start_marker",
    "end_marker", "muted", "warping", "warp_mode", "pitch_coarse", "pitch_fine", "gain",
)


class BoothTimer(ControlSurface):
    def __init__(self, c_instance):
        ControlSurface.__init__(self, c_instance)
        self._buckets = {"song": [], "tracks": [], "focus": [], "clip": []}
        self._dirty = set()
        self._chatty = ChattyFilter()
        self._meter_hot = {}
        self._errors = 0

        self._store = SessionStore(config.DATA_DIR or default_data_dir())
        recovered = self._store.recover(config.MIN_SESSION_SECONDS)
        if recovered:
            self._log("recovered an interrupted session (%s)" % format_duration(recovered["activeSeconds"]))
        self._has_checkpoint = False

        self._clock = ActivityClock(
            config.IDLE_AFTER_SECONDS,
            config.PLAYBACK_GRACE_SECONDS,
            config.SESSION_GAP_SECONDS,
            config.MIN_SESSION_SECONDS,
        )
        self._os = osactivity.probe() if config.USE_OS_INPUT else None
        self._os_errors = 0
        self._last_input_age = None  # seconds since keyboard/mouse input, as of the last poll
        self._set_name = None
        self._next_os_poll = 0.0
        self._next_checkpoint = 0.0
        self._next_status = 0.0
        self._was_active = False
        # Saved totals by day and by set, kept current as sessions are saved.
        self._days, self._sets = self._store.history()
        self._next_display = 0.0
        self._last_mascot = None
        self._last_click = float("-inf")
        self._display = self._control = None
        if config.DISPLAY_PORT:
            try:
                self._display = DisplaySender(config.DISPLAY_PORT)
                self._control = ControlReceiver(config.DISPLAY_PORT + 1)
            except OSError as e:
                # e.g. a second copy of Live already holds the port.
                self._log("display device link unavailable: %r" % (e,))

        self._bind_song()
        for name in ("tracks", "focus", "clip"):
            self._rebuild(name)
        self._clock.interact(time.monotonic())  # opening Live or a set counts
        self._log("started; data in %s; OS input %s" % (self._store.folder, "on" if self._os else "off"))

    # ---- Live calls these ----------------------------------------------

    def update_display(self):
        # Live calls this about every 100 ms: the timer's heartbeat.
        ControlSurface.update_display(self)
        try:
            self._tick()
        except Exception as e:
            self._errors += 1
            if self._errors <= 5:
                self._log("tick error: %r" % (e,))

    def disconnect(self):
        try:
            self._save(self._clock.finish())
            self._store.clear_checkpoint()
        except Exception as e:
            self._log("couldn't save session on exit: %r" % (e,))
        if self._display is not None:
            self._display.send([("mascot", "(-.-)"), ("session", "--:--:--"), ("state", "Live closed")])
            self._display.close()
        if self._control is not None:
            self._control.close()
        for name in self._buckets:
            self._clear(name)
        ControlSurface.disconnect(self)

    # ---- timing ----------------------------------------------------------

    def _tick(self):
        now = time.monotonic()
        for name in list(self._dirty):
            self._dirty.discard(name)
            self._rebuild(name)

        if self._os is not None and now >= self._next_os_poll:
            self._next_os_poll = now + OS_POLL_SECONDS
            self._poll_os()

        if self._control is not None:
            for address, args in self._control.poll():
                # A click flips pause. A button can report one click as two
                # messages (press, release), so messages close together count once.
                if address == "/booth/pause" and now - self._last_click >= CLICK_DEBOUNCE_SECONDS:
                    self._last_click = now
                    self._set_paused(not self._clock.paused, now)

        finished = self._clock.tick(now, time.time(), self.song().is_playing, self._set_name)
        self._save(finished)

        active = self._clock.active
        if active != self._was_active:
            self._was_active = active
            if config.SHOW_STATUS:
                if not self._clock.paused:
                    self.show_message("Booth timer: running" if active else "Booth timer: paused (idle)")
                self._next_status = now + config.STATUS_EVERY_SECONDS

        if self._clock.session is not None:
            if now >= self._next_checkpoint:
                self._next_checkpoint = now + 30.0
                self._store.checkpoint(self._clock.snapshot())
                self._has_checkpoint = True
        elif self._has_checkpoint:
            # The session closed too short to keep, or was saved above.
            self._store.clear_checkpoint()
            self._has_checkpoint = False

        if self._display is not None:
            try:
                self._update_device(now, active)
            except Exception as e:
                # The display is extra: never let it get in the way of timing.
                self._errors += 1
                if self._errors <= 5:
                    self._log("display error: %r" % (e,))

        if active and config.SHOW_STATUS and now >= self._next_status and self._hands_still(now):
            self._next_status = now + config.STATUS_EVERY_SECONDS
            self.show_message(self._status_text())

    def _save(self, record):
        if record is None:
            return
        self._store.append(record)
        self._days[record["date"]] = self._days.get(record["date"], 0) + record["activeSeconds"]
        self._sets[record["set"]] = self._sets.get(record["set"], 0) + record["activeSeconds"]
        self._store.clear_checkpoint()
        self._has_checkpoint = False
        self._log("saved session: %s on %s" % (format_duration(record["activeSeconds"]), record["set"]))

    def _totals(self):
        """(seconds this session, seconds today including this session)."""
        today = local_date(time.time())
        saved = self._days.get(today, 0)
        current = self._clock.session
        if current is None:
            return 0, saved
        session = int(current["active"])
        same_day = local_date(current["start"]) == today
        return session, saved + (session if same_day else 0)

    def _set_paused(self, paused, now):
        if paused == self._clock.paused:
            return
        self._clock.set_paused(paused, now)
        self._next_display = 0.0  # show it right away
        self._log("paused from the device" if paused else "resumed from the device")
        if config.SHOW_STATUS:
            self.show_message("Booth timer: on a break" if paused else "Booth timer: running")

    def _update_device(self, now, active):
        song = self.song()
        playing = song.is_playing
        session, today = self._totals()
        goal_hit = bool(config.DAILY_GOAL_MINUTES) and today >= config.DAILY_GOAL_MINUTES * 60

        # The mascot animates (bobbing on the beat), so it's checked every tick
        # and sent whenever its face changes.
        face = mascot_frame(active, playing, self._clock.paused, goal_hit, int(song.current_song_time), now)
        if face != self._last_mascot:
            self._last_mascot = face
            self._display.send([("mascot", face)])

        if now < self._next_display:
            return
        self._next_display = now + 1.0
        today_line = "Today " + format_duration(today)
        today_key = local_date(time.time())
        days = dict(self._days)
        days[today_key] = today  # counts the session in progress
        streak = streak_days(days, today_key)
        if streak:
            today_line += "  ·  %d-day streak" % streak
        song_line = ""
        if self._set_name and self._set_name != "Untitled":
            on_set = self._sets.get(self._set_name, 0)
            current = self._clock.session
            if current is not None and current["set"] == self._set_name:
                on_set += session
            song_line = "%s  ·  %s" % (self._set_name, format_duration(on_set))
        if self._clock.paused:
            state = "on a break"
        else:
            state = "running" if active else "paused"
        self._display.send([
            ("mascot", face),  # resent each second in case the device was just added
            ("session", clock_text(session)),
            ("goal", goal_bar(today, config.DAILY_GOAL_MINUTES)),
            ("today", today_line),
            ("song", song_line),
            ("state", state),
            ("paused", 1 if self._clock.paused else 0),
            ("button", "Resume" if self._clock.paused else "Pause"),
        ])

    def _status_text(self):
        session, today = self._totals()
        return "Studio time today: %s  |  this session: %s" % (format_duration(today), format_duration(session))

    def _hands_still(self, now):
        # Live shows parameter values in the status bar while you hover or
        # drag, so the time readout waits until you've paused for a moment.
        last = self._clock.last_interaction
        if last is not None and now - last < STILL_SECONDS:
            return False
        return self._last_input_age is None or self._last_input_age >= STILL_SECONDS

    def _poll_os(self):
        try:
            title = self._os.front_title()
            age = self._os.seconds_since_input()
        except Exception as e:
            self._os_errors += 1
            if self._os_errors >= 3:
                self._os = None  # keep timing from Live's events alone
                self._log("OS input check failed, switched off: %r" % (e,))
            return
        self._os_errors = 0
        self._last_input_age = age
        if title is None:
            return  # another app is in front: input there isn't studio time
        if age is not None and age <= OS_POLL_SECONDS + 0.5:
            self._poke()
        name = parse_set_name(title)
        if name:
            self._set_name = name

    # ---- interaction handlers --------------------------------------------

    def _poke(self):
        self._clock.interact(time.monotonic())

    def _mark(self, bucket):
        self._poke()
        self._dirty.add(bucket)

    def _on_song_time(self):
        # Clicking around the arrangement moves the playhead; playback moves
        # it too, so only count it when stopped.
        if not self.song().is_playing:
            self._poke()

    def _on_param(self, param):
        if self.song().is_playing:
            try:
                if param.automation_state == AUTOMATION_PLAYING:
                    return
            except Exception:
                pass
        key = getattr(param, "_live_ptr", id(param))
        if self._chatty.allow(key, time.monotonic()):
            self._poke()

    def _on_meter(self, track):
        try:
            level = track.input_meter_level
            threshold = config.MIDI_METER_THRESHOLD if track.has_midi_input else config.AUDIO_METER_THRESHOLD
        except Exception:
            return
        key = getattr(track, "_live_ptr", id(track))
        hot = level >= threshold
        # Count each new note/hit (crossing the threshold), not a held drone.
        if hot and not self._meter_hot.get(key):
            self._poke()
        self._meter_hot[key] = hot

    # ---- listeners -------------------------------------------------------

    def _listen(self, bucket, obj, prop, handler):
        if obj is None:
            return

        def callback(*_args):
            handler()

        try:
            getattr(obj, "add_%s_listener" % prop)(callback)
        except Exception:
            return  # not every object has every property
        self._buckets[bucket].append((obj, prop, callback))

    def _clear(self, bucket):
        for obj, prop, callback in self._buckets[bucket]:
            try:
                if getattr(obj, "%s_has_listener" % prop)(callback):
                    getattr(obj, "remove_%s_listener" % prop)(callback)
            except Exception:
                pass  # the object was deleted
        del self._buckets[bucket][:]

    def _rebuild(self, bucket):
        self._clear(bucket)
        try:
            {"tracks": self._bind_tracks, "focus": self._bind_focus, "clip": self._bind_clip}[bucket]()
        except Exception as e:
            self._log("couldn't watch %s: %r" % (bucket, e))

    def _bind_song(self):
        song = self.song()
        for prop in SONG_EVENTS:
            self._listen("song", song, prop, self._poke)
        self._listen("song", song, "current_song_time", self._on_song_time)
        self._listen("song", song, "tracks", partial(self._mark, "tracks"))
        self._listen("song", song, "return_tracks", partial(self._mark, "tracks"))
        for prop in SONG_VIEW_EVENTS:
            self._listen("song", song.view, prop, self._poke)
        self._listen("song", song.view, "selected_track", partial(self._mark, "focus"))
        self._listen("song", song.view, "detail_clip", partial(self._mark, "clip"))
        for prop in APP_VIEW_EVENTS:
            self._listen("song", self.application().view, prop, self._poke)

    def _bind_tracks(self):
        song = self.song()
        self._meter_hot.clear()
        for track in list(song.tracks) + list(song.return_tracks) + [song.master_track]:
            for prop in TRACK_EVENTS:
                self._listen("tracks", track, prop, self._poke)
            self._listen("tracks", track, "arm", partial(self._mark, "tracks"))
            self._listen("tracks", track, "devices", partial(self._mark, "focus"))
            mixer = track.mixer_device
            for param in [mixer.volume, mixer.panning] + list(mixer.sends):
                self._listen("tracks", param, "value", partial(self._on_param, param))
            if getattr(track, "can_be_armed", False) and track.arm:
                self._listen("tracks", track, "input_meter_level", partial(self._on_meter, track))

    def _bind_focus(self):
        track = self.song().view.selected_track
        if track is None:
            return
        self._listen("focus", track.view, "selected_device", self._poke)
        watched = 0
        for device in track.devices:
            self._listen("focus", device, "parameters", partial(self._mark, "focus"))
            for param in device.parameters:
                if watched >= config.MAX_WATCHED_PARAMETERS:
                    return
                self._listen("focus", param, "value", partial(self._on_param, param))
                watched += 1

    def _bind_clip(self):
        clip = self.song().view.detail_clip
        for prop in CLIP_EVENTS:
            self._listen("clip", clip, prop, self._poke)

    def _log(self, text):
        self.log_message("BoothTimer: " + text)
