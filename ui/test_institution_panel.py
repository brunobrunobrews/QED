"""Research view uses public questions and evidence, with no private model transcripts."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

from shared import board
from store import jobs as db
import institution_panel as panel
import server


class ResearchPanel(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.out = self.enterContext(tempfile.TemporaryDirectory())
        self.cfg = {"decomposition":{"research":{"chair_led":True},"parallel":{"max_concurrent_agents":3}}}
        Path(self.out,"problem.tex").write_text("Earlier theorem")
        self.enterContext(patch.object(server, "_resolve_project", return_value=self.out))
        self.enterContext(patch.object(server.projects, "config", return_value=self.cfg))
        self.enterContext(patch.object(server.projects, "running", return_value=True))
        self.enterContext(patch.object(server.projects, "heartbeat", return_value=dict(active=[
            dict(call="test"), dict(call="pending",waiting_until=10)])))

    async def get(self, **fields):
        request=AsyncMock()
        request.query_params=dict(id=self.out, **fields)
        response=await server.api_research(request)
        self.assertEqual(response.status_code,200,response.body)
        return json.loads(response.body)

    async def test_linked_work_public_only(self):
        m=board.post(self.out,"strategist","Question",context=dict(thread="discussion"))
        key="M"+str(m["id"])
        j=db.enqueue(self.out,"test","investigation","strategist",dict(thread=key,question="Check X"),target="researcher")
        w=db.enqueue(self.out,"watch","turn","orchestrator",dict(watch="connector"),target="connector")
        db.save(self.out,dict(w,state="done",watch="connector",result=key+" precise citation"))
        db.write(self.out,"insights/"+w["id"],dict(role="connector",statement="Published"))
        db.save(self.out,dict(j,result="not a Board report"))
        thread=panel.thread(self.out,str(m["id"]))
        self.assertEqual({v["text"] for v in thread[0]["linkedWork"]},{"Check X","Published"})
        self.assertNotIn("not a Board report",str(thread))

    async def test_state(self):
        row=db.enqueue(self.out,"job","turn","strategist",dict(question="Which proof?"),target="researcher_j1")
        check=db.enqueue(self.out,"check","verify","researcher_j1",dict(statement="Claim",proof="private evidence"),parent=row)
        db.save(self.out,dict(row,state="waiting",pending=[check["id"]],conversation=["private transcript"]))
        data=await self.get()
        self.assertNotIn("private",json.dumps(data))
        self.assertEqual(data["family"]["limit"],3)
        self.assertEqual(data["family"]["calls"],1)
        self.assertEqual(data["work"][0]["pending"],["verify"])
        self.assertEqual(data["work"][1]["target"],"detailed_verifier")

    async def test_discussion_and_notes(self):
        board.post(self.out,"human","Other thread")
        board.post(self.out,"teacher","Question",to=["human"],type="question",context=dict(decision=True))
        self.assertEqual(len(server.hybrid_snapshot(self.out,self.cfg)["decisions"]),1)
        board.post(self.out,"human","Reply",reply_to=2)
        self.assertEqual([m["id"] for m in await self.get(thread="3")],[2,3])
        self.assertFalse(server.hybrid_snapshot(self.out,self.cfg)["decisions"])
        db.write(self.out,"pages/"+db.key("A/2"),dict(id="A/2",data=dict(report="Public",resume="Private")))
        self.assertEqual(await self.get(page="A/2"),{"report":"Public"})
        with self.assertRaises(ValueError):
            panel.read_page(self.out,"../../problem.tex")

    def test_stages(self):
        tight=dict(proved=False, stages=[])
        state=dict(work=[dict(kind="turn",state="running")],sitting=dict(serial=2))
        flow=panel.stages(state,tight,True)
        self.assertTrue(flow["stages"][1]["active"])
        state["work"][0]["kind"]="pipeline"
        self.assertEqual(panel.stages(state,tight,True),tight)
        state["closure"]="complete"
        self.assertTrue(panel.stages(state,tight,False)["proved"])
