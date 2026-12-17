"""booth_sync.py against a real local HTTP server that behaves like /api/studio."""

import json
import os
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import booth_sync  # noqa: E402


class FakeBooth(object):
    """Just enough of /api/studio: token check, empty-batch 400, idempotent store."""

    def __init__(self, token="secret"):
        self.token = token
        self.stored = {}
        self.requests = 0
        self.down = False
        booth = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                booth.requests += 1
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if body.get("token") != booth.token:
                    return self.answer(401, {"error": "Bad token"})
                if not body.get("sessions"):
                    return self.answer(400, {"error": "Send sessions: [ ... ]"})
                saved, unchanged = [], []
                for s in body["sessions"]:
                    prev = booth.stored.get(s["id"])
                    if not prev or s["activeSeconds"] > prev["activeSeconds"] or (prev["live"] and not s["live"]):
                        booth.stored[s["id"]] = s
                        saved.append(s["id"])
                    else:
                        unchanged.append(s["id"])
                self.answer(200, {"ok": True, "saved": saved, "unchanged": unchanged, "deleted": []})

            def answer(self, code, value):
                data = json.dumps(value).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.url = "http://127.0.0.1:%d/api/studio" % self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def session(sid, seconds, set_name="Night Drive"):
    return {"id": sid * 4, "source": "ableton", "set": set_name, "date": "2026-12-13",
            "start": "2026-12-13T20:00:00-08:00", "end": "2026-12-13T21:00:00-08:00",
            "activeSeconds": seconds, "wallSeconds": seconds}


class SyncTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.booth = FakeBooth()
        self.settings(self.booth.url, "secret")
        self.logs = []

    def tearDown(self):
        self.booth.close()
        self.tmp.cleanup()

    def settings(self, url, token):
        with open(os.path.join(self.dir, "sync.json"), "w") as f:
            json.dump({"url": url, "token": token}, f)

    def finish(self, s):
        with open(os.path.join(self.dir, "sessions.jsonl"), "a") as f:
            f.write(json.dumps(s) + "\n")

    def in_progress(self, s):
        with open(os.path.join(self.dir, "current.json"), "w") as f:
            json.dump(s, f)

    def run_sync(self):
        return booth_sync.sync(self.dir, log=self.logs.append)

    def test_sends_new_sessions_once(self):
        self.finish(session("a1b2", 600))
        self.finish(session("c3d4", 1200))
        self.assertEqual(self.run_sync(), 0)
        self.assertEqual(len(self.booth.stored), 2)
        self.assertEqual(self.booth.requests, 1)
        self.assertEqual(self.run_sync(), 0)
        self.assertEqual(self.booth.requests, 1)  # nothing new: no request at all

    def test_session_in_progress_is_sent_live_then_finished(self):
        s = session("a1b2", 300)
        self.in_progress(s)
        self.run_sync()
        self.assertTrue(self.booth.stored[s["id"]]["live"])
        self.in_progress(dict(s, activeSeconds=900))
        self.run_sync()
        self.assertEqual(self.booth.stored[s["id"]]["activeSeconds"], 900)
        # Live saves it as finished and clears the checkpoint.
        os.remove(os.path.join(self.dir, "current.json"))
        self.finish(dict(s, activeSeconds=960))
        self.run_sync()
        self.assertFalse(self.booth.stored[s["id"]]["live"])
        self.assertEqual(self.booth.stored[s["id"]]["activeSeconds"], 960)

    def test_finished_copy_wins_over_a_stale_checkpoint(self):
        s = session("a1b2", 600)
        self.finish(s)
        self.in_progress(dict(s, activeSeconds=500))  # left behind by a crash
        self.assertEqual([x["live"] for x in booth_sync.local_sessions(self.dir)], [False])

    def test_booth_unreachable_retries_next_run(self):
        self.finish(session("a1b2", 600))
        self.settings("http://127.0.0.1:9/api/studio", "secret")  # nothing listens on port 9
        self.assertEqual(self.run_sync(), 1)
        self.assertIn("retry", self.logs[-1])
        self.settings(self.booth.url, "secret")
        self.assertEqual(self.run_sync(), 0)
        self.assertEqual(len(self.booth.stored), 1)

    def test_bad_token_is_reported_and_nothing_is_marked_sent(self):
        self.finish(session("a1b2", 600))
        self.settings(self.booth.url, "wrong")
        self.assertEqual(self.run_sync(), 2)
        self.assertIn("401", self.logs[-1])
        self.settings(self.booth.url, "secret")
        self.run_sync()
        self.assertEqual(len(self.booth.stored), 1)

    def test_big_backlog_goes_in_batches(self):
        for i in range(450):
            self.finish(session("%04d" % i, 60 + i))
        self.assertEqual(self.run_sync(), 0)
        self.assertEqual(len(self.booth.stored), 450)
        self.assertEqual(self.booth.requests, 3)

    def test_check(self):
        self.assertEqual(booth_sync.check(self.dir, log=self.logs.append), 0)
        self.settings(self.booth.url, "wrong")
        self.assertEqual(booth_sync.check(self.dir, log=self.logs.append), 2)
        self.assertIn("rejected the token", self.logs[-1])
        self.assertEqual(self.booth.stored, {})

    def test_no_settings(self):
        os.remove(os.path.join(self.dir, "sync.json"))
        self.assertEqual(self.run_sync(), 2)

    def test_sends_only_what_the_endpoint_reads(self):
        self.finish(session("a1b2", 600))
        self.run_sync()
        self.assertEqual(set(next(iter(self.booth.stored.values()))),
                         {"id", "start", "end", "activeSeconds", "set", "live"})


if __name__ == "__main__":
    unittest.main()
