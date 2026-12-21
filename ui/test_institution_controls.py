"""Hybrid human decisions are independent from mathematical contributions."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from shared import board
from store import jobs as db
import server
from shared import subprojects


class HybridControls(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.out=self.enterContext(tempfile.TemporaryDirectory())
        self.cfg={"decomposition":{"research":{"chair_led":True},"hitl":{"mode":"hitl"}}}
        Path(self.out,"problem.tex").write_text("Earlier theorem")
        self.enterContext(patch.object(server,"_resolve_project",return_value=self.out))
        self.enterContext(patch.object(server.projects,"config",return_value=self.cfg))
        self.enterContext(patch.object(server.HUB,"broadcast",AsyncMock()))

    async def send(self,op,**data):
        request=AsyncMock()
        request.json.return_value=dict(id=self.out,action=op,**data)
        return await server.api_institution(request)

    async def test_invite_and_release(self):
        gate=db.enqueue(self.out,"gate","project","teacher",dict(question="New"),gated=True)
        self.assertEqual((await self.send("contribute",text="Yes")).status_code,409)
        self.assertEqual((await self.send("participate",joined=True,available=True)).status_code,200)
        row=db.enqueue(self.out,"active","turn","teacher",{},target="teacher")
        msg=board.post(self.out,"teacher","Can you help?",to=["human"],type="question",
                       context=dict(request=True,execution=row["id"]))
        self.assertEqual((await self.send("hold",message=msg["id"],active=True)).status_code,200)
        snapshot=server.hybrid_snapshot(self.out,self.cfg)
        self.assertTrue(snapshot["invitations"][0]["waiting"])
        await self.send("participate",joined=True,available=False)
        self.assertFalse(db.rows(self.out,"human_waits")[0]["active"])
        result=await self.send("contribute",text="Yes",to=["@teacher"],reply_to=msg["id"])
        self.assertEqual(result.status_code,200)
        self.assertEqual(db.job(self.out,gate["id"])["state"],"approval")
        self.assertFalse(board.read_all(self.out)[-1]["context"]["director"])
        self.assertEqual(server.hybrid_snapshot(self.out,self.cfg)["invitations"],[])

    async def test_director_can_open_a_discussion_before_start(self):
        from hybrid import wakes as dispatch
        import institution_panel
        self.cfg["prover"]={"mode":"loose"}
        self.assertEqual((await self.send("direct",text="Who?",thread="discussion")).status_code,409)
        response=await self.send("direct",text="Compare with @teacher",to=["cartographer"],thread="discussion")
        self.assertEqual(response.status_code,200)
        opening=board.read_all(self.out)[0]
        self.assertEqual(opening["context"]["thread"],"discussion")
        self.assertEqual(set(opening["to"]),{"teacher","cartographer"})
        self.assertFalse(db.rows(self.out))
        dispatch.initialize(self.out,self.cfg)
        for _ in range(2):
            dispatch.route(self.out,self.cfg)
        self.assertEqual(sorted(r["target"] for r in db.rows(self.out)),["cartographer","teacher"])
        answer=board.post(self.out,"teacher","Suggestion",reply_to=opening["id"])
        self.assertEqual(len(institution_panel.thread(self.out,str(answer["id"]))),2)
        self.assertEqual((await self.send("direct",text="No",thread="discussion",
                         reply_to=answer["id"],to=["teacher"])).status_code,409)

    async def test_generalization_preserves_original(self):
        self.assertEqual((await self.send("generalize",text="New")).status_code,409)
        new=self.enterContext(tempfile.TemporaryDirectory())
        row=db.enqueue(self.out,"submit","submit","strategist",{})
        db.save(self.out,dict(row,verified="Old proof",state="done"))
        db.write(self.out,"goal",dict(digest=subprojects.lineage(self.out)[-1]))
        db.write(self.out,"closure",dict(state="complete",execution=row["id"]))
        with patch.object(server.projects,"create",return_value=new), patch.object(server,"_save_brief") as brief:
            self.assertEqual((await self.send("generalize",text="New")).status_code,200)
            self.assertIn("Old proof",brief.call_args.args[1])
        self.assertEqual(db.read(new,"prior")["theorem"],"Earlier theorem")
        self.assertEqual(db.read(self.out,"closure")["state"],"complete")
