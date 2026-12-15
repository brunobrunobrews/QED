from pathlib import Path
import tempfile
import unittest
import server
import projects
import model_handoff
from decomposition_prover import reports_pass
from roles import apply_tier, seat


class AgentRoles(unittest.TestCase):
    def setUp(self):
        self.cfg = projects.with_agent_roles({
            "tiers": {"worker": {"provider": "codex", "model": "gpt-6.3-astra"}},
            "pipeline": {"literature_survey": {"provider": "claude"}},
            "decomposition": {"models": {"strategist": {"tier": "strategist"}}},
        })

    def test_auxiliary_roles_and_pin(self):
        c = projects.apply_quick(self.cfg, librarian="gpt-test")
        for role in ("literature_survey", "proof_summary"):
            self.assertEqual(apply_tier(c, c["pipeline"][role])["model"], "gpt-test")
        self.assertFalse({"verdict", "librarian", "librarian_agent"} & set(projects.AGENTS))
        projects.apply_quick(c, literature_survey="gpt-custom", librarian="gpt-new")
        self.assertEqual(projects.quick(c)["literature_survey_model_id"], "gpt-custom")
        projects.apply_quick(c, literature_survey="inherit")
        self.assertEqual(projects.quick(c)["literature_survey_model_id"], "gpt-new")

    def test_seats_and_all(self):
        c = projects.apply_quick(self.cfg, strategist_count=5, strategist="gpt-test")
        for i in range(1, 6):
            self.assertEqual(seat(c, i)["model"], "gpt-test")
        projects.apply_quick(c, strategist_3="gpt-custom", regulator="gpt-custom")
        projects.apply_quick(c, all_agents="gpt-6.3-astra")
        q = server._quick_controls(c)
        self.assertEqual(len(q["roles"]), 4)
        self.assertEqual({r["model_id"] for r in q["agents"]}, {"gpt-6.3-astra"})

    def test_activity_distinguishes_panel_seats_from_chair(self):
        cfg = projects.apply_quick(self.cfg, strategist_count=3, strategist="gpt-test",
                                   strategist_2="gpt-custom")
        cfg["decomposition"]["strategist"]["enabled"] = True
        beat = {"active": [{"call": "strategist_1_map"}, {"call": "strategist_3_map_critique"}]}
        with tempfile.TemporaryDirectory() as root:
            rows = {r["role"]: r for r in server.agents_panel.agent_rows(root, beat, cfg)}
        self.assertFalse(rows["strategist"]["active"])
        self.assertTrue(rows["strategist_1"]["active"])
        self.assertTrue(rows["strategist_3"]["active"])
        self.assertNotIn("strategist_4", rows)
        self.assertIn("gpt-custom", rows["strategist_2"]["model"])
        self.assertEqual(server.agents_panel.role_of("strategist_chair_map"), "strategist")

    def test_specialists_follow_live_role_but_keep_pins(self):
        with tempfile.TemporaryDirectory() as root:
            model_handoff.publish(root, "run", "architect", "codex", "gpt-new", "high")
            cfg = projects.apply_quick(self.cfg, cartographer="gpt-pinned", adversarial=True)
            self.assertIsNone(model_handoff.override(root, "run", cfg, "cartographer"))
            for role in ("adversarial_reviewer", "lemma_verifier"):
                key, change = model_handoff.override(root, "run", cfg, role)
                self.assertEqual((key, change["model"]), ("architect", "gpt-new"))

    def test_live_role_and_direct_override(self):
        with tempfile.TemporaryDirectory() as root:
            model_handoff.publish(root, "run", "librarian", "codex", "gpt-new", "high")
            model_handoff.publish(root, "run", "proof_summary", "codex", "gpt-only", "high")
            for role in ("literature_survey", "proof_summary"):
                _, data = model_handoff.override(root, "run", self.cfg, role)
                self.assertEqual(data["model"], "gpt-only" if role == "proof_summary" else "gpt-new")

    def test_fail_closed_without_verdict_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp, "report.md")
            for body, expected in [("", False), ("Looks plausible", False),
                                    ("Overall Verdict: FAIL", False), ("Overall Verdict: PASS", True)]:
                report.write_text(body, "utf8")
                self.assertEqual(reports_pass(str(report)), expected)

    def test_effort_does_not_pin_strategist_model(self):
        c = projects.apply_quick(self.cfg, strategist="gpt-first", strategist_1_effort="medium")
        projects.apply_quick(c, strategist="gpt-second")
        role = seat(c, 1)
        self.assertEqual(role["model"], "gpt-second")
        self.assertEqual(role["reasoning_effort"], "medium")
