"""Sends Booth Timer sessions to the Booth (/api/studio).

macOS runs this every 5 minutes (install_sync.sh sets that up), whether or
not Live is open. Each run sends:
  - finished sessions the Booth hasn't confirmed yet (sessions.jsonl)
  - the session in progress, if Live is open (current.json), so the Booth's
    Session Log shows today's time while you're still working

Nothing is lost if the Booth is unreachable: unconfirmed sessions are simply
sent again next run. Resending is safe; the Booth keeps one copy per session.

Settings: sync.json in the data folder, {"url": "...", "token": "..."}.
Self-contained (standard library only), so it runs with the Mac's own python3.

    python3 booth_sync.py           send what's new
    python3 booth_sync.py --dry-run show what would be sent
    python3 booth_sync.py --check   test the url and token, saving nothing
"""

import json
import os
import sys
import urllib.error
import urllib.request

BATCH = 200
TIMEOUT = 20


def data_dir():
    if sys.platform.startswith("win"):
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.path.expanduser("~/.local/share")
    return os.path.join(base, "BoothTimer")


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return default


def write_json(path, value):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(value, f)
    os.replace(tmp, path)


def local_sessions(folder):
    """Every session on this Mac, newest copy per id. The one in progress is live."""
    sessions = {}
    try:
        with open(os.path.join(folder, "sessions.jsonl"), encoding="utf-8") as f:
            for line in f:
                try:
                    s = json.loads(line)
                except ValueError:
                    continue  # a half-written line from a crash
                if s.get("id"):
                    sessions[s["id"]] = dict(s, live=False)
    except FileNotFoundError:
        pass
    current = read_json(os.path.join(folder, "current.json"), None)
    if current and current.get("id") and current["id"] not in sessions:
        sessions[current["id"]] = dict(current, live=True)
    return list(sessions.values())


def stamp(session):
    """What the Booth has to have confirmed for this session to be up to date."""
    return [session.get("activeSeconds", 0), bool(session.get("live"))]


def pending(sessions, confirmed):
    return [s for s in sessions if confirmed.get(s["id"]) != stamp(s)]


def payload(session):
    keys = ("id", "start", "end", "activeSeconds", "set", "live")
    return {k: session[k] for k in keys if k in session}


def post(url, token, sessions):
    body = json.dumps({"token": token, "sessions": [payload(s) for s in sessions]}).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, method="POST",
        headers={"Content-Type": "application/json", "User-Agent": "BoothTimerSync/1"},
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return json.loads(response.read().decode("utf-8"))


def sync(folder, dry_run=False, send=post, log=print):
    """One run. Returns an exit code: 0 ok (or nothing to do), 1 retry later, 2 needs fixing."""
    settings = read_json(os.path.join(folder, "sync.json"), {})
    url, token = settings.get("url"), settings.get("token")
    if not url or not token:
        log("No url/token in %s. Run install_sync.sh." % os.path.join(folder, "sync.json"))
        return 2

    confirmed_path = os.path.join(folder, "synced.json")
    confirmed = read_json(confirmed_path, {})
    todo = pending(local_sessions(folder), confirmed)
    if not todo:
        return 0
    if dry_run:
        for s in todo:
            log("would send %s  %s  %ss%s" % (s["id"][:8], s.get("set"), s.get("activeSeconds"), " (in progress)" if s.get("live") else ""))
        return 0

    sent = 0
    for i in range(0, len(todo), BATCH):
        batch = todo[i:i + BATCH]
        try:
            result = send(url, token, batch)
        except urllib.error.HTTPError as e:
            detail = e.read().decode("utf-8", "replace")[:200]
            log("Booth refused the sessions (%s): %s" % (e.code, detail))
            return 2 if e.code in (400, 401, 404, 413) else 1
        except (urllib.error.URLError, OSError, ValueError) as e:
            log("Couldn't reach the Booth, will retry: %s" % (e,))
            return 1
        answered = set(result.get("saved", []) + result.get("unchanged", []) + result.get("deleted", []))
        for s in batch:
            if s["id"] in answered:
                confirmed[s["id"]] = stamp(s)
        write_json(confirmed_path, confirmed)  # after every batch, so progress survives a failure
        sent += len(result.get("saved", []))
    if sent:
        log("Sent %d session update%s to the Booth." % (sent, "" if sent == 1 else "s"))
    return 0


def check(folder, send=post, log=print):
    """Tests the url and token without saving anything: an empty batch passes
    the token check and is then refused as empty (400). Returns an exit code."""
    settings = read_json(os.path.join(folder, "sync.json"), {})
    try:
        send(settings.get("url", ""), settings.get("token", ""), [])
    except urllib.error.HTTPError as e:
        if e.code == 400:
            log("Connected: the Booth accepted the token.")
            return 0
        if e.code == 401:
            log("The Booth rejected the token. Use the same WIDGET_SECRET your Shortcuts use.")
        elif e.code == 404:
            log("The Booth has no /api/studio yet at %s. Deploy it first." % settings.get("url"))
        else:
            log("Unexpected answer from the Booth: %s" % e.code)
        return 2
    except (urllib.error.URLError, OSError, ValueError) as e:
        log("Couldn't reach the Booth: %s" % (e,))
        return 1
    log("Unexpected: the Booth accepted an empty batch.")
    return 2


def main():
    args = sys.argv[1:]
    if "--check" in args:
        sys.exit(check(data_dir()))
    sys.exit(sync(data_dir(), dry_run="--dry-run" in args))


if __name__ == "__main__":
    main()
