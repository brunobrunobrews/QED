import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from starlette.requests import Request

import server
import board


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
