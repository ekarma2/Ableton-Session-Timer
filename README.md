# Booth Timer for Ableton Live

A Live 12 control surface script that counts the time you're actually working
in Live and leaves out the time Live sits idle. It works on Mac and Windows
and runs in every set without adding anything to your tracks. Sessions are
saved locally, ready to sync to the Booth.

## Install

**Mac:** in Terminal, from this folder: `sh install.sh`
(add your User Library path in quotes if it isn't `~/Music/Ableton/User Library`).

**Windows:** `powershell -ExecutionPolicy Bypass -File install.ps1`
(add `-UserLibrary "<path>"` if it isn't in Documents\Ableton).

Then restart Live, open Settings > Link, Tempo & MIDI, pick **BoothTimer** in
an empty Control Surface slot, and leave its Input and Output set to None.
It runs on its own from then on.

The status bar shows `Booth timer: running`, and about once a minute
`Studio time today: 1h 05m | this session: 42m`. The time readout waits until
you've paused for a few seconds, so it doesn't replace parameter values Live
is showing while you work.

Updating: run the installer again and restart Live.

## Seeing the time: Booth Timer Display

Live paints its own hover text over the status bar, so for a clock you can
glance at, drag **User Library > Booth Timer > Booth Timer Display** onto your
master track. Audio passes through untouched. It shows:

- **a mascot**: bobs on the beat while you play `♪ (•‿•)ノ`, watches while you
  edit `(•_•)`, sleeps when the timer pauses `(-_-) zZ`, and has tea on a
  break `( ˘▽˘)っ旦`. Stars once you hit your daily goal.
- **this session's time**, ticking (`0:42:13`)
- **a daily goal bar**: `▰▰▰▰▰▱▱▱▱▱  1h 40m / 3h 00m`. Set the goal with
  `DAILY_GOAL_MINUTES` in `config.py` (0 hides it).
- **today's total and your streak**: days in a row with studio time. It
  isn't broken until a day ends with none.
- **this song's total**: time on the current set across every session
- **Pause / Resume**: stops the timer counting, for a call or a break.
  Working in Live while paused doesn't count. Pause resets when Live restarts.

To have it in every new set, add it to an empty set and use Settings > File &
Folder > Save Current Set as Default.

The script does the tracking either way; the device only displays it. It gets
the time from the script over `127.0.0.1` port 9178, so nothing leaves the
computer. If the device shows `waiting for timer`, the BoothTimer control
surface isn't selected. To rebuild the device after changing it:
`python3 device/build_device.py`.

## Sending sessions to the Booth (Mac)

Once, in Terminal from this folder: `sh install_sync.sh`. It asks for your
Booth token (the `WIDGET_SECRET` your Shortcuts use), checks the connection,
and sets macOS to send sessions every 5 minutes in the background, whether or
not Live is open.

Sessions appear in the Booth's Session Log (Studio page) tagged **LIVE**, and
count toward the weekly goal, the streak and the year view. The session you're
in shows as **● NOW** and updates as you work. If the Booth can't be reached,
sessions wait on the Mac and go next time. Delete one in the Booth and it stays
deleted.

- Check what would be sent: `python3 ~/Library/Application\ Support/BoothTimer/booth_sync.py --dry-run`
- Log: `~/Library/Logs/BoothTimerSync.log`
- Stop it: `sh install_sync.sh --remove`

## What counts as active

You're active for **2 minutes** after your last touch, or **5 minutes** while
the transport is playing so listen-backs still count. Any of these counts as a
touch:

- keyboard, mouse or trackpad input while Live or one of its plugin windows is
  the front app (no permissions needed)
- transport, tempo, loop, selecting tracks, scenes, clips and devices, renaming,
  muting and soloing, editing notes and clips, adding tracks and devices
- moving a mixer or device parameter, which covers MIDI-controller knobs.
  Automation playback doesn't count, and neither does a parameter that changes
  nonstop for more than 30 s, such as a mapped LFO.
- playing notes into an armed track

Input to another app doesn't count, even with Live open behind it.

If you're idle for 30 minutes, the session closes, and your next touch starts a
new one. Opening a different set also starts a new session. Sessions shorter
than a minute aren't saved. All of these limits are in `BoothTimer/config.py`;
edit it there and reinstall.

The script only listens to Live. It never changes your set, so nothing it does
shows up in your undo history.

## Where the data goes

- Mac: `~/Library/Application Support/BoothTimer/sessions.jsonl`
- Windows: `%APPDATA%\BoothTimer\sessions.jsonl`

One line per session:

```json
{"id": "9f2c…", "source": "ableton", "set": "Night Drive", "date": "2026-12-13",
 "start": "2026-12-13T20:14:03-08:00", "end": "2026-12-13T22:41:50-08:00",
 "activeSeconds": 6420, "wallSeconds": 8867}
```

`current.json` is the session in progress, saved every 30 s. If Live crashes,
that session is saved the next time Live starts.

`python3 report.py` prints the last 14 days.

## Troubleshooting

Live writes the script's messages to its Log.txt. Search it for `BoothTimer:`.
The startup line says whether the keyboard/mouse check is on.

- Mac: `~/Library/Preferences/Ableton/Live 12.x/Log.txt`
- Windows: `%APPDATA%\Ableton\Live 12.x\Preferences\Log.txt`

If that check fails, the script switches it off, logs why and keeps timing
from Live's events.

## Tests

`python3 -m unittest discover tests` runs the timing logic and the script
itself against a stand-in for Live's API.
