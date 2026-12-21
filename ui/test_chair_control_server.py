"""A Orchestrator reply with a qed-control block changes the running project for the operator."""
import json
import tempfile
import unittest
from unittest.mock import patch

from shared import board
from modes.tight import chair_control
from shared import model_runner
import projects
import server
from shared import settings


class ChairControlServer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = tmp.name
        self.cfg = {"prover": {"mode": "tight"}, "decomposition": {
            "max_decompositions": 3,
            "strategist": {"enabled": True, "count": 3, "max_reframes": 1, "stagnation_after": 3}}}
        projects.save_config(self.root, self.cfg)
        beat = dict(switch_run="run-1", live_strategy_controls=True, live_branches=True)
        self.enterContext(patch.object(projects, "heartbeat", return_value=beat))
        self.enterContext(patch.object(projects, "running", return_value=True))
        self.enterContext(patch.dict(model_runner._HB, dir=self.root, switch_run="run-1"))

    def apply(self, payload, choices=None):
        choices = choices or {"b1": {"attempt": 4, "current": "ST7"}}
        actions, reason = chair_control.parse(
            "```qed-control\n" + json.dumps(payload) + "\n```", sorted(choices))
        return server._apply_chair_controls(self.root, actions, reason, choices)

    def test_settings_rounds_and_jumps_for_the_operator(self):
        note = self.apply({"actions": [
            {"do": "set", "key": "max_decompositions", "value": 20},
            {"do": "set", "key": "stagnation_after", "value": 5},
            {"do": "convene", "mode": "REFRAME"},
            {"do": "jump", "branch": "b1", "to": "revise_plan"}], "reason": "operator asked"})
        saved = projects.config(self.root)
        self.assertEqual(saved["decomposition"]["max_decompositions"], 3)
        self.assertEqual(saved["decomposition"]["strategist"]["stagnation_after"], 5)
        with patch("shared.model_runner.run_id", return_value="run-1"):
            self.assertEqual(settings.plans(self.root, saved)["max_decompositions"], 3)
            self.assertEqual(settings.strategist(self.cfg, self.root)["stagnation_after"], 5)   # live, before relaunch
        self.assertEqual(chair_control.requested_round(self.root)["mode"], "REFRAME")
        self.assertEqual(chair_control.pending_jump(self.root, "b1")["to"], "revise_plan")
        self.assertIn("Skipped max_decompositions.", note)
        self.assertIn("Set stagnation_after = 5.", note)
        posts = board.read_all(self.root)
        self.assertTrue(any("Orchestrator actions" in m.get("text", "") and "human" in m.get("to", [])
                            for m in posts), posts)

    def test_rejected_settings_are_reported_not_hidden(self):
        with patch.object(server, "_save_settings",
                          return_value=server.JSONResponse({"error": "nope"}, status_code=400)):
            note = self.apply({"actions": [{"do": "set", "key": "branches", "value": 2}], "reason": "r"})
        self.assertIn("Not set (branches = 2): nope", note)

    def test_grant_skipped_for_chair_managed_project(self):
        note = self.apply({"actions": [{"do": "grant_plans", "branch": "b1", "plans": 2}], "reason": "r"},
                          {"b1": {"attempt": 4, "current": None}})
        self.assertIn("Skipped grant_plans.", note)


if __name__ == "__main__":
    unittest.main()
