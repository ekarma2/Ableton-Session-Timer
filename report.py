"""Print logged studio time:  python report.py  [days, default 14]"""

import os
import sys
from collections import defaultdict
from datetime import date, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from BoothTimer.clock import format_duration  # noqa: E402
from BoothTimer.store import SessionStore, default_data_dir  # noqa: E402

days = int(sys.argv[1]) if len(sys.argv) > 1 else 14
store = SessionStore(default_data_dir())
since = (date.today() - timedelta(days=days - 1)).isoformat()

by_day = defaultdict(list)
for s in store.sessions():
    if s.get("date", "") >= since:
        by_day[s["date"]].append(s)

if not by_day:
    print("No sessions in the last %d days (%s)" % (days, store.sessions_path))
grand = 0
for day in sorted(by_day):
    total = sum(s["activeSeconds"] for s in by_day[day])
    grand += total
    sets = ", ".join(sorted({s["set"] for s in by_day[day]}))
    print("%s  %8s  %s" % (day, format_duration(total), sets))
if by_day:
    print("%-10s  %8s" % ("total", format_duration(grand)))
