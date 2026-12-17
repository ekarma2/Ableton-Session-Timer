"""The display device's mascot, goal bar and streak: plain text, no Live
dependencies. The device shows whatever strings these return."""

from datetime import date, timedelta

from .clock import format_duration


def mascot_frame(active, playing, on_break, goal_hit, beat, now):
    """The mascot's face right now.

    beat: the song position in whole beats (it bobs once per beat).
    now:  any running clock in seconds (drives blinking and snoring).
    """
    if on_break:
        return "( ˘▽˘)っ旦"  # tea break: you pressed Pause
    if not active:
        return "(-_-) z" if int(now // 2) % 2 == 0 else "(-_-) zZ"
    if playing:
        note = "★" if goal_hit else "♪"
        return "%s (•‿•)ノ" % note if beat % 2 == 0 else "ヽ(•‿•) %s" % note
    if now % 5.0 < 0.2:
        return "(-‿-)" if goal_hit else "(-_-)"  # a blink
    return "(★‿★)" if goal_hit else "(•_•)"


def goal_bar(today_seconds, goal_minutes, width=10):
    if not goal_minutes:
        return ""
    goal = goal_minutes * 60
    if today_seconds >= goal:
        return "▰" * width + "  goal hit ✓"
    filled = int(width * today_seconds // goal)
    return "%s%s  %s / %s" % ("▰" * filled, "▱" * (width - filled),
                              format_duration(today_seconds), format_duration(goal))


def streak_days(day_totals, today, min_seconds=60):
    """Days in a row with studio time, ending today, or yesterday if you
    haven't worked yet today (the streak isn't broken until the day ends)."""
    day = date.fromisoformat(today)
    if day_totals.get(today, 0) < min_seconds:
        day -= timedelta(days=1)
    count = 0
    while day_totals.get(day.isoformat(), 0) >= min_seconds:
        count += 1
        day -= timedelta(days=1)
    return count
