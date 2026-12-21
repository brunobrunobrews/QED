import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from shared import agent_runner
from modes.tight import institution
from shared import knowledge
from shared import lemma_bank
from shared import private_review
from modes.tight import research_landscape
from shared import subprojects as sp


class Memory(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = str(self.root)
        self.dir = knowledge.folder(self.out)
        self.folder = self.dir / "hybrid"
        self.folder.mkdir()
        (self.root / "problem.tex").write_text("Parity")
        self.cfg = {"decomposition":{"parallel":{"max_concurrent_agents":3}}}
        self.note = dict(claim="Odd cycle", conditions="Triangle", evidence="three edges", next="Test five")

    def test_replay_preserves_identity_and_invalidates_stale_questions(self):
        path = self.dir / "note-abc.json"
        sp.write(path, self.note)
        first = institution.consolidate(self.out)
        self.assertEqual(first, institution.consolidate(self.out))
        self.assertEqual(sp.read_object(path), self.note)
        (key, row, _), = knowledge.questions(self.out)
        self.assertEqual(key, self.root.name + "/note-abc")
        self.assertTrue(row["retrospective"])
        self.assertEqual(row["test"], "Test five")
        sp.write(path, dict(self.note, next="Changed"))
        self.assertEqual(list(knowledge.questions(self.out)), [])

    def test_decisions_survive_journal_window_and_ignore_unfinished(self):
        sp.write(self.folder / "1.json", dict(action="branches", reason="Kuratowski test",
                 resume_when="vertex witness", done=True, result="unsuccessful"))
        sp.write(self.folder / "10.json", dict(action="pause", reason="Kuratowski unresolved"))
        record, = institution.recall(self.out, "Kuratowski")
        self.assertTrue(record["id"].endswith("/decision-1"))
        self.assertEqual("vertex witness", record["context"]["resume_when"])
        self.assertTrue(knowledge.search(self.out, record["id"])[0]["statement"]["outcome"])
        self.assertFalse(institution.recall(self.out, "Kuratowski", exclude=[1]))

    def test_reporting_cannot_certify(self):
        item = lemma_bank.add(self.out, "judge", "blocked", 1, 1, 1,
                              kind="failed_approach", status="verified")
        self.assertEqual(item["status"], "reported")
        lemma_bank.set_status(self.out, item["id"], "verified")
        self.assertEqual(lemma_bank.get(self.out, item["id"])["status"], "reported")
        knowledge.save_note(self.out, "worker", dict(self.note, category="technique", status="verified"))
        row = next(r for r in knowledge.records(self.out) if r["kind"] == "technique")
        self.assertEqual(row["status"], "provisional")

    async def test_nomination_does_not_prove_or_fund(self):
        knowledge.save_note(self.out, "worker", dict(self.note, category="observation", resume_when="Odd witness"))
        source, = knowledge.records(self.out)
        key = source["id"]
        answer = dict.fromkeys(("established","provisional","refuted","open","unused","owners"),"none")
        answer["nominate"] = [dict(source=key, why="shared"), dict(source="fake", why="fake")]
        runner = agent_runner.Scripted({"private_teacher":json.dumps(answer), "private_monitor":'{"leads":[]}'})
        with agent_runner.use(runner):
            await research_landscape.refresh(self.out, self.cfg, None)
        nom, = research_landscape.portfolio(self.out)["nominations"]
        self.assertEqual(nom["source"], key)
        self.assertFalse(lemma_bank.load(self.out))
        with patch.object(private_review, "check_claim", AsyncMock(return_value=("VERIFIED","parity"))):
            reply = await institution.verify(self.out, self.cfg, None, key)
            self.assertIn("error", await institution.verify(self.out, self.cfg, None, "sibling/L1"))
            self.assertEqual(reply, await institution.verify(self.out, self.cfg, None, key))
            private_review.check_claim.assert_awaited_once()
        self.assertEqual(lemma_bank.get(self.out,reply["bank_id"])["statement"],"Triangle\nOdd cycle")
        self.assertEqual(lemma_bank.prune_missing(self.out), [])

    async def test_stale_evidence_cannot_pass(self):
        path = self.dir / "note-abc.json"
        sp.write(path, self.note)
        async def replace(*args):
            sp.write(path, dict(self.note, evidence="new"))
            return "VERIFIED", "old"
        with patch.object(private_review, "check_claim", replace):
            result = await institution.verify(self.out, self.cfg, None, self.root.name + "/note-abc")
        self.assertIn("error", result)
        self.assertFalse(lemma_bank.load(self.out))
