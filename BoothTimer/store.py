"""Session storage: one JSON line per finished session, plus a checkpoint of
the session in progress so a crash loses at most 30 seconds."""

import json
import os
import sys


def default_data_dir():
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.path.expanduser("~/.local/share")
    return os.path.join(base, "BoothTimer")


class SessionStore(object):
    def __init__(self, folder):
        self.folder = folder
        os.makedirs(folder, exist_ok=True)
        self.sessions_path = os.path.join(folder, "sessions.jsonl")
        self.current_path = os.path.join(folder, "current.json")

    def append(self, record):
        with open(self.sessions_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    def checkpoint(self, record):
        tmp = self.current_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(record, f, ensure_ascii=False)
        os.replace(tmp, self.current_path)

    def clear_checkpoint(self):
        try:
            os.remove(self.current_path)
        except FileNotFoundError:
            pass

    def recover(self, min_seconds):
        """Save a session left behind by a crash. Returns it, or None."""
        try:
            with open(self.current_path, encoding="utf-8") as f:
                record = json.load(f)
        except FileNotFoundError:
            return None
        except ValueError:
            record = None
        self.clear_checkpoint()
        if record and record.get("activeSeconds", 0) >= min_seconds:
            self.append(record)
            return record
        return None

    def sessions(self):
        try:
            with open(self.sessions_path, encoding="utf-8") as f:
                lines = f.readlines()
        except FileNotFoundError:
            return []
        out = []
        for line in lines:
            try:
                out.append(json.loads(line))
            except ValueError:
                continue  # a half-written line from a crash
        return out

    def history(self):
        """({date: seconds}, {set name: seconds}) over every saved session."""
        days, sets = {}, {}
        for s in self.sessions():
            seconds = s.get("activeSeconds", 0)
            days[s.get("date")] = days.get(s.get("date"), 0) + seconds
            sets[s.get("set")] = sets.get(s.get("set"), 0) + seconds
        return days, sets

    def total_for(self, date):
        return sum(s.get("activeSeconds", 0) for s in self.sessions() if s.get("date") == date)
