"""Interface preferences: the sounds (default on) and notifications (default off) switches."""
import os
import tempfile
import unittest
from unittest.mock import patch

import projects
import server


class SoundPrefs(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        for name, value in (("ROOT", temp.name), ("PREFS_PATH", os.path.join(temp.name, ".ui_prefs.json"))):
            patcher = patch.object(projects, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_sounds_default_on(self):
        self.assertEqual(server._load_prefs()["sounds"], "on")

    def test_sounds_saved_and_kept(self):
        self.assertEqual(server._save_prefs({"sounds": "off"})["sounds"], "off")
        self.assertEqual(server._save_prefs({"theme": "light"})["sounds"], "off")
        self.assertEqual(server._load_prefs()["sounds"], "off")

    def test_notify_default_off_and_saved(self):
        self.assertEqual(server._load_prefs()["notify"], "off")
        self.assertEqual(server._save_prefs({"notify": "on"})["notify"], "on")
        self.assertEqual(server._save_prefs({"notify": "maybe"})["notify"], "on")

    def test_bad_value_ignored(self):
        server._save_prefs({"sounds": "off"})
        self.assertEqual(server._save_prefs({"sounds": "loud"})["sounds"], "off")


if __name__ == "__main__":
    unittest.main()
