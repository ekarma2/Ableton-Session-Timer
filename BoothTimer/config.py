# Booth Timer settings. Edit, then restart Live (or reselect the control surface).

# No activity for this long and the timer stops counting.
IDLE_AFTER_SECONDS = 60

# While the transport is playing you're probably listening back, so the timer
# keeps counting for this long after your last touch before it goes idle.
PLAYBACK_GRACE_SECONDS = 300

# Idle this long and the session closes; your next touch starts a new one.
SESSION_GAP_SECONDS = 30 * 60

# Sessions shorter than this (opening Live to check something) aren't saved.
MIN_SESSION_SECONDS = 60

# Count keyboard/mouse/trackpad input while Live is the front app, and read
# the set name from Live's title bar. Turn off to rely on Live events alone.
USE_OS_INPUT = True

# Show "Studio time today" in Live's status bar while you work.
SHOW_STATUS = True
STATUS_EVERY_SECONDS = 60

# Ports for the Booth Timer Display device (local only): the script sends on
# DISPLAY_PORT and hears the Pause button on DISPLAY_PORT + 1. 0 turns the
# device link off. If you change it, rebuild the device (device/build_device.py).
DISPLAY_PORT = 9178

# Daily studio-time goal shown as a progress bar on the device. 0 hides it.
DAILY_GOAL_MINUTES = 60

# Device parameters watched on the selected track (catches MIDI-controller
# knob tweaks). Capped to keep huge racks cheap.
MAX_WATCHED_PARAMETERS = 512

# Playing an armed track counts as activity when its input meter jumps above
# these levels (0-1). MIDI tracks: any note. Audio: loud enough to not be noise.
MIDI_METER_THRESHOLD = 0.02
AUDIO_METER_THRESHOLD = 0.5

# Where sessions are saved. None = %APPDATA%\BoothTimer (Windows) or
# ~/Library/Application Support/BoothTimer (Mac).
DATA_DIR = None
