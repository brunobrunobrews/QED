"""Offline weekly meter tests. Never launch a provider or use local session data."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import quota_brakes as brakes


class QuotaTests(unittest.TestCase):
    def setUp(self):
        self.now = int(time.time())
        self.window = dict(used_percent=60, window_minutes=10080, resets_at=self.now + 5000)

    def event(self, **rates):
        return json.dumps(dict(type="event_msg", timestamp=datetime.fromtimestamp(
            self.now, timezone.utc).isoformat(), payload=dict(type="token_count",
            rate_limits={"limit_id": "codex", **rates}))).encode()

    def test_identify_week_by_duration_in_either_position(self):
        short = self.window | dict(used_percent=99, window_minutes=300)
        for rates in (dict(primary=self.window), dict(primary=short, secondary=self.window)):
            self.assertEqual(brakes._weekly(self.event(**rates), self.now)["remaining"], 40)
        for sample in (short, self.window | dict(used_percent=-3), self.window | dict(resets_at=self.now)):
            self.assertIsNone(brakes._weekly(self.event(primary=sample), self.now))
        self.assertIsNone(brakes._weekly(self.event(primary=self.window, limit_id="unrelated"), self.now))
        self.assertIsNone(brakes._weekly(b"broken", self.now))

    def test_cache_expires_and_new_samples_replace_old(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, CODEX_HOME=tmp):
            path = Path(tmp, "sessions/2026/12/13/example.jsonl")
            path.parent.mkdir(parents=True)
            path.write_bytes(self.event(primary=self.window) + b"\n")
            meter = brakes.CodexMeter()
            self.assertEqual(meter.read()["remaining"], 40)
            self.now += 10
            with path.open("ab") as out:
                out.write(self.event(secondary=self.window | dict(used_percent=62)))
            with patch.object(time, "time", return_value=self.now):
                self.assertEqual(meter.read()["remaining"], 38)
            with patch.object(time, "time", return_value=self.now + 5001):
                self.assertIsNone(meter.read())

    def test_rules_and_separate_thresholds_for_shared_meter(self):
        keys = ["codex/a", "codex/b"]
        cfg = {"usage_limit": {"weekly_brakes": {keys[0]: 20, keys[1]: 40}}}
        with patch.object(brakes, "assigned", return_value=dict(zip(keys, ["A", "B"]))), patch.object(
                brakes._codex, "read", return_value={"remaining": 35}):
            self.assertIn("B has 35%", brakes.snapshot(cfg)["hit"])
            del cfg["usage_limit"]["weekly_brakes"][keys[1]]
            self.assertIsNone(brakes.snapshot(cfg)["hit"])
            for v in (0, True, -7, 101, "40"):
                with self.assertRaises(ValueError):
                    brakes.rules({"usage_limit": {"weekly_brakes": {keys[0]: v}}})

    def test_local_meter_is_per_model_and_expires(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(Path, "home", return_value=Path(tmp)):
            path = Path(tmp, ".qed/weekly_quota.json")
            path.parent.mkdir()
            path.write_text(json.dumps({"claude/a": dict(remaining=39, reset=self.now+50),
                                        "gemini/b": dict(remaining=21, reset=self.now-50)}))
            meters = brakes.readings(["claude/a", "claude/b", "gemini/b"])
            self.assertEqual(list(meters), ["claude/a"])
            self.assertEqual(meters["claude/a"]["remaining"], 39)
