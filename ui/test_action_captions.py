"""Activity describes the public outcome of old and current journals."""
from pathlib import Path
import tempfile
import unittest

import server
from store import jobs as db


class Captions(unittest.TestCase):
    def setUp(self):
        self.out = self.enterContext(tempfile.TemporaryDirectory())
        Path(self.out,"problem.tex").write_text("Goal")

    def test_sitting_uses_accepted_commands_instead_of_raw_text(self):
        child = db.enqueue(self.out,"test","investigation","strategist",dict(question="Which disks?"),
                           target="researcher_j1")
        private = db.enqueue(self.out,"private","verify","strategist",dict(question="Hidden"))
        row = db.enqueue(self.out,"seat","turn","orchestrator",{},target="strategist")
        row.update(sitting=3,conversation=[dict(answer="Hidden transcript",effects=[
            dict(action="start",result={"id":child["id"]}),dict(action="verify",result={"id":private["id"]}),
            dict(error="Rejected",action="pause"),dict(action="end-sitting")])])
        db.save(self.out,row)
        db.write(self.out,"9",dict(agent="strategist",execution=row["id"],action="turn",done=True,reason="Programme update"))
        journal = server._orchestrator_action(self.out)
        step=journal["steps"][0]
        self.assertEqual(step["agent"],"Attention Allocator")
        self.assertEqual(step["reason"],"Which disks?")
        self.assertEqual(step["caption"],"Start investigation")
        self.assertEqual(journal["action"]["choices"][0]["target"],"researcher_j1")
        self.assertNotIn("Hidden",str(journal))

    def test_report_and_older_sibling_refresh(self):
        job = db.enqueue(self.out,"watch/7","turn","orchestrator",dict(watch="teacher",sources=["M1","M2"]),target="teacher")
        db.write(self.out,"7",dict(agent="teacher",execution=job["id"],action="turn",reason="turn",done=False))
        db.write(self.out,"8",dict(agent="connector",action="turn",reason="turn",done=False))
        def version():
            return server._build_activity(self.out,{},{"active":[]})["orchestrator"]
        v=version()
        report="UPDATE — a consequence " + "x"*1200
        db.write(self.out,"7",dict(agent="teacher",execution=job["id"],action="turn",reason="turn",done=True,result=report))
        self.assertNotEqual(v,version())
        j=server._orchestrator_action(self.out,7)
        self.assertEqual(j["steps"][1]["caption"],"Knowledge synthesis · 2 sources")
        self.assertEqual(j["action"]["result"],report)
        self.assertNotIn("turn",[s["reason"] for s in j["steps"]])
