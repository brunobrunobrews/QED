import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from starlette.requests import Request

import server
import diff_view
from modes.tight import strategies
import telemetry
from shared import board


class BoardExpansionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.enterContext(patch.object(server, "_resolve_project", return_value=folder.name))

    def fetch(self, message_id):
        return server.api_board_message(Request({
            "type": "http", "query_string": f"id=test&message={message_id}".encode(),
        }))

    def test_complete_reply_on_demand_only(self):
        reply = "Proof step " * 12000 + "Last line."
        msg, = board.ingest_response_posts(self.root, "decomposer", reply)
        self.assertTrue(msg["context"]["has_full_text"])
        self.assertLessEqual(len(msg["text"]), 651)
        self.assertNotIn("Last line.", board.format_messages(board.read_all(self.root)))
        self.assertEqual(json.loads(self.fetch(msg["id"]).body)["text"], reply)

    def test_structured_output_is_preserved(self):
        reply = "Plan\n\n```yaml\nstrategies: []\n```"
        msg, = board.ingest_response_posts(self.root, "strategist", reply)
        self.assertNotIn("strategies:", msg["text"])
        self.assertEqual(board.full_response(self.root, msg["id"]), reply)

    def test_explicit_posts_stay_intact(self):
        body = "An answer. " * 100
        msg = board.post(self.root, "human", body)
        self.assertEqual(board.full_response(self.root, msg["id"]), body.strip())
        self.assertFalse((self.root / "board/responses").exists())

    def test_legacy_preview_only_recovered_if_unambiguous(self):
        reply = "route " * 150 + "verified"
        msg = board.post(self.root, "strategist_1", board._response_digest(reply),
                         context={"auto_summary": True})
        panel = self.root / "strategies/panel"
        panel.mkdir(parents=True)
        (panel / "map_a1_ideation_1.md").write_text("unrelated", encoding="utf8")
        self.assertEqual(self.fetch(msg["id"]).status_code, 404)
        (panel / "map_a2_ideation_1.md").write_text(reply, encoding="utf8")
        self.assertEqual(json.loads(self.fetch(msg["id"]).body)["text"], reply)
        (panel / "map_a3_ideation_1.md").write_text(reply + " twice", encoding="utf8")
        self.assertEqual(self.fetch(msg["id"]).status_code, 404)
        self.assertEqual(self.fetch("invalid").status_code, 400)

    def test_long_prose_in_board_and_inbox(self):
        reply = "A finding with details. " * 86 + "Exception at the end."
        item, = board.ingest_response_posts(self.root, "proof_summary", reply)
        self.assertEqual(item["text"], reply)
        self.assertEqual(telemetry.inbox_items(str(self.root))[0]["detail"], reply)
        self.assertEqual(json.loads(self.fetch(item["id"]).body)["text"], reply)

    def test_inbox_separates_questions_from_notices(self):
        board.post(self.root, "orchestrator", "Quota brake triggered.", to=["human"], type="event")
        board.post(self.root, "teacher", "Can you clarify?", to=["human"], type="question")
        items = telemetry.inbox_items(str(self.root))
        self.assertEqual([(i["kind"], i["from"]) for i in items], [("question", "teacher"), ("notice", "orchestrator")])

    def test_file_names_are_not_math(self):
        import tex
        link = "the [90-vertex certificate](tmp/kempe_32_both_90.md) and tmp/kempe_32_both.py hold"
        self.assertEqual(tex.md(link), link)
        self.assertEqual(tex.md("T_k^2 = k^3"), "$T_k^2 = k^3$")

    def test_strategy_fields_survive_storage_and_table_rendering(self):
        Path(strategies.map_file(self.root)).write_text("strategies: [{id: ST1}]", encoding="utf8")
        strategies.assign(self.root, 1)
        long = ("Concrete evidence " * 130) + "Final hypothesis."
        judgment = dict.fromkeys(("gap", "strongest", "next", "reopen_if", "level_evidence",
                                  "other_gaps", "if_proved"), long)
        judgment.update(verdict="BLOCKED")
        strategies.record_judgment(self.root, "ST1", 1, judgment)
        stored = strategies.last_judgment(self.root, "ST1")
        for field, value in judgment.items():
            self.assertEqual(stored[field], value)
        strategies.render(self.root)
        self.assertIn(long, (self.root / "strategies/STRATEGIES.md").read_text("utf8"))

    def test_legacy_judge_message_and_route_recover_only_matching_artifact(self):
        Path(strategies.map_file(self.root)).write_text("strategies: [{id: ST1}]", encoding="utf8")
        strategies.assign(self.root, 1)
        result = "Partial result " * 40 + "Final result."
        gap = "Boundary case " * 11 + "claim " + "More detail " * 50 + "Final gap."
        advice = "Check parity " * 50 + "Final advice."
        Path(strategies.judgment_file(self.root, 1, "ST1")).write_text(
            f"VERDICT: BLOCKED\n**Strongest result:** {result}\n**Exact gap:** {gap}\n"
            f"**Next attempt:** {advice}\n", encoding="utf8")
        strategies.record_judgment(self.root, "ST1", 1, dict(
            verdict="BLOCKED", gap=gap[:400], strongest=result[:400], next=advice[:400]))
        card = server._build_routes(str(self.root))["cards"][0]
        self.assertIn("Final result.", card["strongest"])
        self.assertIn("Final gap.", card["blocker"])
        self.assertEqual(card["judgments"][0]["next"], advice)
        msg = board.post(self.root, "strategy_judge", "[b1] Strategy ST1 after attempt 1: BLOCKED. Gap: " + gap[:160])
        self.assertIn("Final gap.", server._board_text(self.root, msg))
        self.assertEqual(len(gap[:160].rstrip()), 159)
        msg["from"] = "orchestrator"
        self.assertIn("Final gap.", server._board_text(self.root, msg))
        for wrong in (gap[:160].replace("Boundary", "Unrelated"), "x" * 160):
            msg["text"] = "[b1] Strategy ST1 after attempt 1: BLOCKED. Gap: " + wrong
            self.assertNotIn("Final gap.", server._board_text(self.root, msg))

    def test_proof_step_notes_keep_final_lines(self):
        long = "Consider the other endpoint. " * 50 + "Final constraint."
        findings = diff_view.parse_verifier_findings(f"### STEP1\n**Verdict:** FAIL\n**Issues:** {long}")
        self.assertEqual(findings["STEP1"]["issues"], long)
        response = diff_view.parse_prover_responses(f"STEP1 FIXED: {long}")
        self.assertEqual(response["STEP1"]["note"], long)
