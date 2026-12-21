"""Offline checks for strategy-scoped lemma bank sharing."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from modes.tight import prover as dp
from shared import lemma_bank as bank
from modes.tight import prechecks
from modes.tight import strategies
from shared import strategist_panel


class StrategyBankTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.out = directory.name
        self.bank = Path(self.out, "lemmas")
        Path(strategies.map_file(self.out)).write_text(
            "strategies: [{id: ST1}, {id: ST2}]\nranking: [ST1, ST2]\n", encoding="utf-8")
        strategies.assign(self.out, 1, preferred="ST1")
        strategies.assign(self.out, 2, preferred="ST2")
        strategies.assign(self.out, 3, keep="ST1")
        dp.configure_bank(self.out, {"decomposition": {"parallel": {"cross_pollinate": True}}})

    def add(self, statement, attempt=1, **kw):
        return bank.add(self.out, "key_prover@b1", statement, attempt, 1, 1, **kw)

    def notices(self, attempt, branch="b1"):
        return [l["id"] for l in bank.new_for(self.out, f"key_prover@{branch}", attempt)]

    def reviewed_pair(self):
        for sid, a in (("ST1", 1), ("ST2", 2)):
            strategies.record_judgment(self.out, sid, a, dict(
                verdict="VIABLE", strongest=f"proved bound {a}", gap="missing equality case",
                next="test boundary", reopen_if=""))
        strategies.assign(self.out, 4, keep="ST2")

    def test_unreadable_bank_is_never_overwritten(self):
        self.add("first lemma")
        lemmas = Path(bank._path(self.out, "lemmas.json"))
        damaged = lemmas.read_text(encoding="utf-8")[:-5]
        lemmas.write_text(damaged, encoding="utf-8")
        with self.assertRaises(ValueError):
            self.add("second lemma")
        self.assertEqual(lemmas.read_text(encoding="utf-8"), damaged)

    def test_switch_on_one_branch_then_resume_on_another(self):
        self.add("private draft")
        self.add("delayed", status="verified")
        self.add("shared", scope="general", status="verified")
        self.add("dead end", kind="failed_approach", status="verified")
        self.assertEqual(self.notices(1), ["L1", "L2", "L3", "L4"])
        self.assertEqual(self.notices(2), [])
        self.assertEqual(self.notices(3, "b2"), [])
        self.assertEqual([l["id"] for l in bank.visible_for(self.out, 3)],
                         ["L1", "L2", "L3", "L4"])
        bank.bump_round(self.out)
        self.assertEqual(self.notices(2), [])
        bank.bump_round(self.out)
        self.assertEqual(self.notices(2), [])
        self.reviewed_pair()
        self.assertEqual(self.notices(2), [])  # no retroactive change
        self.assertEqual(self.notices(4), ["L2", "L3", "L4"])
        self.assertEqual(self.notices(4, "b2"), [])
        self.assertEqual(len(bank.new_for(self.out, "decomposer@b2", 4)), 3)

    def test_legacy_attempts_and_branch_cursors_with_pending_checkpoint(self):
        self.add("old draft")
        path = self.bank / "lemmas.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        del data[0]["source"]["strategy"]
        path.write_text(json.dumps(data), encoding="utf-8")
        (self.bank / "cursors.json").write_text('{"key_prover@b1": ["L1"]}', encoding="utf-8")
        status = strategies.status_file(self.out)
        Path(status).rename(status + ".ready")
        self.assertEqual(self.notices(3), ["L1"])
        self.assertEqual(self.notices(2), [])
        self.assertEqual(bank.load(self.out)[0]["source"]["strategy"], "ST1")

    def test_unassigned_attempts_do_not_form_one_strategy(self):
        self.add("unassigned", attempt=4)
        self.assertEqual(self.notices(4), ["L1"])
        self.assertEqual(self.notices(5), [])
        self.assertEqual(self.notices(1), [])

    def test_legacy_timer_does_not_enable_broad_exchange(self):
        self.reviewed_pair()
        self.add("independent", status="verified")
        for value in ("off", False, None, 0):
            with self.subTest(value=value):
                dp.configure_bank(self.out, {"decomposition": {"parallel": {"cross_pollinate_after": value}}})
                self.assertFalse(bank.visible_for(self.out, 2))
                self.assertFalse(bank.visible_for(self.out, 4))
                self.assertTrue(bank.visible_for(self.out, 3))

    def test_search_prompts_panel_and_citations_share_one_policy(self):
        self.add("private pentagon", status="verified")
        self.add("common square", 2, status="verified", scope="general")
        prompt = bank.prover_section(self.out, "key_prover@b1", 2, 1, 1)
        view = strategist_panel.review_bank(self.out, 2, "EXPAND", {})
        self.assertIn(view, prompt)
        self.assertIn("private pentagon", (self.bank / "LEMMAS.md").read_text(encoding="utf-8"))
        self.assertIn("common square", Path(view).read_text(encoding="utf-8"))
        self.assertFalse(strategist_panel.review_bank(self.out, 2, "MAP", {}))
        proof = "[[bank:L1]]"
        for text in [prompt, Path(view).read_text(encoding="utf-8"),
                     bank.ask(self.out, "pentagon", 2),
                     bank.cited_section(self.out, proof, "verifier", attempt=2)]:
            self.assertNotIn("private pentagon", text)
        self.assertIn("unavailable", prechecks.run(proof, "", {}, self.out, attempt=2)["report"])
        self.assertNotIn("L1", bank.lookup(self.out, 2))
        bank.bump_round(self.out)
        bank.bump_round(self.out)
        self.reviewed_pair()
        self.assertIn("private pentagon", bank.ask(self.out, "pentagon", 4))
        self.assertIn("private pentagon", bank.cited_section(self.out, proof, "verifier", attempt=4))
        view = bank.agent_view(self.out, 4)
        self.assertIn("private pentagon", Path(view).read_text(encoding="utf-8"))
        bank.set_status(self.out, "L1", "refuted")
        bank.set_status(self.out, "L2", "archived")
        self.assertFalse(bank.agent_view(self.out, 4))
        self.assertNotIn("private pentagon", Path(view).read_text(encoding="utf-8"))
        self.assertFalse(bank.visible_for(self.out, 3))

    def test_independent_proposals_are_judged_separately(self):
        self.assertEqual(self.add("claim")["id"], "L1")
        self.assertEqual(self.add("claim", 2)["id"], "L2")
        self.assertEqual(self.add("claim", 3)["id"], "L1")
        bank.apply_judgments(self.out, "Lemma L2: VERIFIED", "a2r1p1")
        self.assertEqual(bank.get(self.out, "L1")["status"], "proposed")
        self.assertEqual(bank.get(self.out, "L2")["status"], "verified")

    def test_notice_limit_does_not_discard_unshown_entries(self):
        for i in range(11):
            self.add(f"draft {i}")
        args = (self.out, "key_prover@b1", 1, 1, 1)
        self.assertFalse(bank.prover_section(*args, can_search=False, can_add=False))
        first = bank.prover_section(*args)
        self.assertIn("**L10**", first)
        self.assertNotIn("**L11**", first)
        self.assertEqual(self.notices(3, "b2"), ["L11"])


class FindingReply(unittest.TestCase):
    def test_a_banked_claim_reports_its_real_status(self):
        from shared import knowledge
        with tempfile.TemporaryDirectory() as out:
            first = knowledge.bank_entry(out, "key_prover", dict(claim="Every cut is even.", proof="Parity."), {})
            bank.set_status(out, first["id"], "verified")
            again = knowledge.bank_entry(out, "teacher", dict(claim="Every cut is even.", proof="Again."), {})
        self.assertEqual((again["id"], again["status"]), (first["id"], "verified"))
