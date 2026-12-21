import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from starlette.datastructures import FormData, UploadFile

import server
import projects
from shared import model_runner


class PromptTests(unittest.IsolatedAsyncioTestCase):
    async def test_attach(self):
        with tempfile.TemporaryDirectory() as root, patch.object(server, "_resolve_project", return_value=root), patch.object(server.HUB, "broadcast"):
            request = AsyncMock()
            request.form.return_value = FormData([
                ("files", UploadFile(io.BytesIO(content), filename="notes.txt"))
                for content in (b"first", b"second")])
            result = json.loads((await server.api_upload_attachments(request)).body)
            self.assertEqual(result["saved"], ["notes.txt", "notes (2).txt"])
            help_dir = Path(root, "human_help")
            brief = (help_dir / "strategist_brief.md").read_text("utf8")
            for name, expected in zip(result["saved"], ("first", "second")):
                self.assertIn(name, brief)
                self.assertEqual((help_dir / "brief_files" / name).read_text(), expected)

    def test_gpt_efforts(self):
        for model, cap in [("gpt-6.3-astra", "persistent"), ("gpt-6.2-astra", "ultra"),
                           ("gpt-6-luna", "max"), ("gpt-5.5", "xhigh")]:
            self.assertEqual(model_runner.codex_efforts(model)[-1], cap)
            self.assertEqual(model_runner.codex_reasoning_effort(dict(model=model, reasoning_effort="persistent")), cap)
        self.assertEqual(projects.effort_label("codex", "xhigh"), "Extra High")
        self.assertEqual(projects.effort_label("codex", "persistent"), "Persistent")
        self.assertEqual(model_runner.codex_reasoning_effort(dict(model="gpt-6.3-astra")), "ultra")

    def test_astra_menu(self):
        for effort in ("low", "max", "ultra", "persistent"):
            cfg = projects.apply_quick({}, architect="gpt-6.3-astra", architect_effort=effort)
            role = next(r for r in server._quick_controls(cfg)["roles"] if r["id"] == "architect")
            self.assertEqual(role["efforts"], [["low", "Light"], ["medium", "Medium"],
                ["high", "High"], ["xhigh", "Extra High"], ["max", "Max"], ["ultra", "Ultra"], ["persistent", "Persistent"]])
            self.assertEqual(role["effort"], effort)
