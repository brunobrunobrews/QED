from pathlib import Path
import tempfile
import unittest
import server
import projects
from shared import model_handoff
from modes.tight.prover import reports_pass
from shared.roles import apply_tier, seat


class AgentRoles(unittest.TestCase):
    def test_key_prover_inherits_strategist_and_keeps_overrides(self):
        from shared import roles
        from shared import seminar
        cfg = self.cfg
        cfg["tiers"].update(strategist=dict(provider="codex", model="gpt-lead", reasoning_effort="high"),
                            architect=dict(provider="codex", model="gpt-plan", reasoning_effort="medium"))
        for old in ({}, {"tier": "architect"}):
            cfg["decomposition"]["models"]["key_prover"] = old
            self.assertEqual(roles.agent(cfg, "key_prover")["model"], "gpt-lead")
            self.assertEqual(projects.quick(cfg)["key_prover_effort"], "high")
            self.assertEqual(model_handoff.role_for(cfg, "key_prover"), "strategist")
        old["reasoning_effort"] = "persistent"
        projects.with_orchestrator(cfg)
        self.assertEqual(old["tier"], "strategist")
        self.assertEqual(seminar.model(cfg,"key_prover")["reasoning_effort"], "persistent")
        self.assertEqual(server._resolve_chat_role_cfg(cfg, "key_prover_j3")["model"], "gpt-lead")
        projects.apply_quick(cfg, key_prover="gpt-custom")
        projects.apply_quick(cfg, strategist="gpt-new")
        self.assertEqual(roles.agent(cfg,"key_prover")["model"],"gpt-custom")
        self.assertIsNone(model_handoff.role_for(cfg,"key_prover"))
        projects.apply_quick(cfg, key_prover="inherit")
        self.assertEqual(roles.agent(cfg,"key_prover")["model"],"gpt-new")

    def setUp(self):
        self.cfg = projects.with_agent_roles({
            "tiers": {"worker": {"provider": "codex", "model": "gpt-6.3-astra"}},
            "pipeline": {"literature_survey": {"provider": "claude"}},
            "decomposition": {"models": {"strategist": {"tier": "strategist"}}},
        })

    def test_hybrid_pill_and_orchestrator_upgrade(self):
        from shared import roles
        self.cfg["tiers"].pop("orchestrator")  # Before the tier split
        self.cfg["tiers"]["strategist"] = dict(provider="codex", model="gpt-6.3-astra", reasoning_effort="high")
        self.cfg["decomposition"]["models"]["strategist"] = dict(provider="codex", model="gpt-6.3-astra",
                                                                 reasoning_effort="persistent")
        self.cfg["agent_pins"] = ["chair"]
        for mode in ("hybrid", "loose", "hybrid", "tight"):
            projects.apply_quick(self.cfg, harness_mode=mode)
            self.assertEqual(projects.quick(self.cfg)["harness_mode"], mode)
        self.assertEqual(projects.quick(self.cfg)["orchestrator_effort"], "persistent")
        projects.apply_quick(self.cfg, orchestrator_effort="medium")
        self.assertEqual(roles.agent(self.cfg, "strategist")["reasoning_effort"], "medium")
        self.assertEqual(seat(self.cfg, 1)["reasoning_effort"], "high")

    def test_chair_is_a_separate_model_from_panel_seats(self):
        from shared import roles
        self.cfg["tiers"]["strategist"] = dict(provider="codex", model="gpt-6.3-astra", reasoning_effort="high")
        self.cfg["tiers"]["orchestrator"] = dict(self.cfg["tiers"]["strategist"], reasoning_effort="medium")
        projects.apply_quick(self.cfg, chair="GPT-6.3 Astra", chair_effort="persistent")
        self.assertEqual(roles.agent(self.cfg, "strategist")["reasoning_effort"], "persistent")
        self.assertEqual([seat(self.cfg, n)["reasoning_effort"] for n in range(1, 4)], ["high"] * 3)
        self.assertEqual(projects.quick(self.cfg)["chair_effort"], "persistent")
        projects.apply_quick(self.cfg, chair="inherit")
        self.assertEqual(roles.agent(self.cfg, "strategist")["reasoning_effort"], "medium")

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
        self.assertEqual(len(q["roles"]), 5)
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
