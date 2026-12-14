import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import server
import projects


def request(**data):
    req = AsyncMock()
    req.json.return_value = data
    return req


class ProjectLifecycle(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name, "runs")
        self.enterContext(patch.object(projects, "ROOT", str(self.root)))
        self.enterContext(patch.object(projects, "EXTERNAL", str(self.root / ".external.json")))
        self.enterContext(patch.object(server.HUB, "broadcast"))
        cfg = projects.apply_quick({}, strategist="gpt-6.3-astra")
        self.path = projects.create("example", cfg=cfg)
        self.project = Path(self.path)

    async def test_restart_and_fork_keep_brief_and_rebase_attachment(self):
        files = self.project / "human_help" / "brief_files"
        files.mkdir(parents=True)
        (files / "test.tex").write_bytes(b"abc")
        server._save_brief(self.path, "Read the notes \u2014 carefully")
        (self.project / "strategies").mkdir()
        option = {"kind": "scratch"}
        res = await server.api_resume(request(id=self.path, option=option, start=False))
        self.assertEqual(res.status_code, 200)
        self.assertFalse((self.project / "strategies").exists())
        fork = Path(server.fork_project(self.path, option))
        for folder in [self.project, fork]:
            brief = (folder / "human_help/strategist_brief.md").read_text("utf8")
            attachment = folder / "human_help/brief_files/test.tex"
            self.assertIn("notes \u2014 carefully", brief)
            self.assertIn(str(attachment), brief)
            self.assertEqual(attachment.read_bytes(), b"abc")
            self.assertTrue((folder / "problem.tex").is_file())

    async def test_delete_requires_stopped_and_confirmed(self):
        data = dict(id=self.path, name=projects.name(self.path), external=False)
        self.assertEqual((await server.api_delete_project(request(**data))).status_code, 409)
        data["confirmed"] = True
        with patch.object(projects, "running", return_value=True):
            self.assertEqual((await server.api_delete_project(request(**data))).status_code, 409)
        self.assertTrue(self.project.exists())
        self.assertEqual((await server.api_delete_project(request(**data))).status_code, 200)
        self.assertEqual(projects.all_dirs(), [])
        self.assertTrue(next((self.root / ".trash").glob("*/problem.tex")).is_file())
        self.assertEqual((await server.api_delete_project(request(**data))).status_code, 404)

    async def test_external_remove_only_detaches(self):
        path = self.root.parent / "external"
        path.mkdir()
        (path / "problem.tex").write_text("test")
        self.assertTrue(projects.add_external(str(path)))
        data = dict(id=str(path), name=projects.name(str(path)), confirmed=True)
        self.assertEqual((await server.api_delete_project(request(**data, external=False))).status_code, 409)
        self.assertEqual((await server.api_delete_project(request(**data, external=True))).status_code, 200)
        self.assertNotIn(str(path), projects.all_dirs())
        self.assertTrue((path / "problem.tex").is_file())

    async def test_active_effort_published_for_role_then_seat(self):
        beat = {"switch_run": "test", "live_effort": True}
        with patch.object(projects, "running", return_value=True), patch.object(projects, "heartbeat", return_value=beat):
            for key, value in [("strategist_effort", "high"), ("strategist_1_effort", "medium")]:
                res = await server.api_update_config(request(id=self.path, quick={key: value}))
                self.assertEqual(json.loads(res.body)["effortTiming"], "next")
        live = json.loads((self.project / ".qed-handoffs/efforts.json").read_text())["assignments"]
        self.assertEqual(live["strategist_1"][-1], "medium")
        self.assertEqual(live["strategist_2"][-1], "high")
