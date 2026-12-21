import tempfile
import unittest
import server
import projects
from shared import model_handoff


class Levels(unittest.TestCase):
    def test_heartbeat_reports_watcher_support_only_while_live(self):
        import json, time
        from pathlib import Path
        with tempfile.TemporaryDirectory() as out:
            Path(out,"heartbeat.json").write_text(json.dumps(dict(ts=time.time(), watcher_effort=True)))
            self.assertTrue(projects.heartbeat(out,True)["watcher_effort"])
            self.assertFalse(projects.heartbeat(out,False)["watcher_effort"])

    def test_every_watcher_has_settings_on_any_config(self):
        from hybrid import wakes
        for cfg in ({}, projects.load_config(projects.ORIGINAL_CONFIG_PATH)):
            quick = projects.quick(cfg)
            for role in wakes.ROLES:
                self.assertIn(role+"_model_id", quick)
                self.assertIn(role, quick["watcher_efforts"])

    def test_role_setting_is_live_and_preserves_model(self):
        cfg = projects.apply_quick({},teacher="gpt-6.3-astra",teacher_effort="high")
        before = projects.quick(cfg)
        updated = projects.apply_quick(cfg,watcher_efforts={"teacher":dict(routine="low",deep="xhigh")})
        after = projects.quick(updated)
        self.assertEqual(before["teacher_model_id"],after["teacher_model_id"])
        self.assertEqual(before["teacher_effort"],after["teacher_effort"])
        with tempfile.TemporaryDirectory() as out:
            beat = dict(live_effort=True,switch_run="test")
            self.assertEqual(server._publish_effort_settings(out,beat,after,[]),"next")
            def read(key):
                return model_handoff.live_effort(out,"test",key,"codex","gpt-6.3-astra")
            self.assertEqual(read("watch/teacher/deep"),"xhigh")
            self.assertEqual(read("watch/teacher/routine"),"low")
            self.assertEqual(read("teacher"),"high")
            fixed = projects.apply_quick(updated,watcher_efforts={"teacher":dict(dynamic=False)})
            server._publish_effort_settings(out,beat,projects.quick(fixed),[])
            self.assertEqual(read("watch/teacher/deep"),"fixed")
        with self.assertRaises(ValueError):
            projects.apply_quick(cfg,watcher_efforts={"teacher":{"routine":"unknown"}})
        with self.assertRaises(ValueError):
            projects.apply_quick(cfg,watcher_efforts={"researcher":{"deep":"low"}})
