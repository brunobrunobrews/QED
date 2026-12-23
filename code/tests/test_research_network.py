"""Offline tests. No provider or live project needed."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch,AsyncMock

from shared import agent_runner
from shared import board
from hybrid import actions
from hybrid import commands as cmd
from hybrid import wakes as dispatch
from hybrid import loop as engine
from store import jobs as db
from shared import knowledge
from shared import lemma_bank as bank
from hybrid import migrate as migrate_hybrid
from hybrid import mail as network_mail
from hybrid import events as net_events
from hybrid import opening as net


class Network(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out=Path(tmp.name)
        (self.out/"problem.tex").write_text("Goal",encoding="utf8")
        self.cfg={"decomposition":{"research":{"chair_led":True},"strategist":{"count":3}}}
        dispatch.initialize(self.out,self.cfg)
        self.row=dict(target="key_prover",id="unit",line="unit",role="key_prover",seat="key_prover#1")
        self.runner=agent_runner.Scripted({})
        self.enterContext(agent_runner.use(self.runner))

    async def send(self,text,ident=None):
        v,d=cmd.parse(text)
        return (await actions.execute(self.out,self.cfg,self.row,v,d,ident or text))[0]

    async def test_cap_and_identity(self):
        with self.assertRaises(ValueError):
            await self.send("summon teacher\nquestion: more")
        with self.assertRaises(ValueError):
            await self.send("summon orchestrator\nquestion: organize")
        call="summon researcher\nspecialty: enumerators\nquestion: organize"
        receipt=await self.send(call)
        self.assertEqual(receipt,await self.send(call))
        job=db.job(self.out,receipt["id"])
        job["number"]=1
        dispatch.seat(self.out,job)
        self.assertEqual(job["role"],"researcher")
        with self.assertRaises(ValueError):
            await actions.execute(self.out,self.cfg,job,*cmd.parse("pause\nstop"),"a")
        self.assertEqual(actions.targets(self.out,self.cfg,[receipt["address"]]),[receipt["address"]])
        self.assertNotEqual(receipt["address"],(await self.send(call,"different"))["address"])
        lock=net.writer(self.out,job)
        try:
            self.assertIs(net.writer(self.out,job),False)
        finally:
            lock.close()

    async def test_opening_freezes_evidence(self):
        net.opening(self.out,self.cfg)
        board.post(self.out,"human","New opinion")
        net.opening(self.out,self.cfg)
        jobs=db.rows(self.out)
        self.assertEqual(len(jobs),3)
        with patch("shared.private_review.ask",new=AsyncMock(return_value={"mechanism":"A"})) as ask:
            await engine.perform(self.out,self.cfg,None,"",{},dict(jobs[0],number=1),None)
            self.assertNotIn("New opinion",json.dumps(ask.await_args.args[-1]))
            self.assertTrue(ask.await_args.args[-1]["independent"])

    async def test_approval_is_bound_to_summon(self):
        with patch("shared.family_chair.human_review",return_value=True):
            receipt=await self.send("summon researcher\nspecialty: census\nquestion: test count")
            self.assertEqual(receipt["state"],"approval")
            self.assertEqual(db.rows(self.out,"roster"),[])

    async def test_listener(self):
        sub=await self.send("listen reply M1 --wake")
        board.post(self.out,"human","reply",reply_to=1)
        for i in range(2):
            net_events.notify(self.out,board.read_all(self.out))
        self.assertEqual(sum(bool(m["context"].get("listener")) for m in board.read_all(self.out)),1)
        self.assertFalse(net_events.records(self.out)[0]["active"])
        with self.assertRaises(ValueError):
            net_events.record(self.out,dict(target="teacher"),"unlisten",dict(args=[sub["id"]],body=""),"bad")

    async def test_consequences_never_certify(self):
        for s in ("Alpha","Beta","Gamma","Delta"):
            bank.add(self.out,"teacher",s,1,1,1)
        # Historical argument records remain evaluable read-only in the graph engine.
        first=net.argument(self.out,self.row,dict(args=["L1","L2","L3"],confidence="high",conditions="none",proof="first"),"a1")
        net.argument(self.out,self.row,dict(args=["L4","L3"],conditions="none",proof="second"),"a2")
        self.assertNotIn("L3",(await self.send("what-if L1 L2"))["reachable"])
        self.assertIn("L3",(await self.send("what-if L4 --exploratory"))["reachable"])
        with patch("shared.private_review.check_claim",new=AsyncMock(return_value=("VERIFIED","ok"))):
            await engine.private(self.out,self.cfg,None,2,"verify",dict(args=[first]))
        self.assertNotIn("L3",(await self.send("what-if L1"))["reachable"])
        self.assertIn("L3",(await self.send("what-if L1 L2"))["reachable"])
        self.assertEqual(bank.get(self.out,"L3")["status"],"proposed")
        self.assertEqual((await self.send("without L1"))["reachable"],[])
        self.assertEqual(set((await self.send("requires L3"))["gaps"]),{"L1","L2","L3","L4"})

    async def test_messenger_listener_uses_private_one_shot_delivery(self):
        for i,query in enumerate(["listen finding roots", "listen finding maps --recruit\nTry a map"]):
            m=board.post(self.out,"human","Tell me when relevant",to=["network"],type="question")
            dispatch.route(self.out,self.cfg)
            self.runner.script["private_messenger_"]=json.dumps(dict(query=query))
            row=next(j for j in db.rows(self.out) if j["data"].get("message")==m["id"])
            await network_mail.respond(self.out,self.cfg,None,row)
            await network_mail.respond(self.out,self.cfg,None,row)
            notice,=db.rows(self.out,"network")
            self.assertEqual(notice["author"],"human")
            self.assertFalse(notice["wake"] or notice["recruit"])
        self.assertEqual(len(self.runner.calls),2)

    async def test_messenger_forwards_once(self):
        m=board.post(self.out,"human","Where did we use this?",to=["network"],type="question",context=dict(director=True))
        dispatch.route(self.out,self.cfg)
        self.runner.script["private_messenger_"]='{"forward":"@cartographer"}'
        row=db.rows(self.out)[0]
        for i in range(2):
            await network_mail.respond(self.out,self.cfg,None,row)
        self.assertEqual(len(self.runner.calls),1)
        self.assertEqual(len(db.rows(self.out)),2)
        target=db.rows(self.out)[1]
        self.assertEqual(target["data"]["question"],m["text"])
        self.assertEqual(target["target"],"synthesizer")
        self.assertEqual(len([x for x in board.read_all(self.out) if x["reply_to"]==m["id"]]),1)
        self.assertFalse(db.rows(self.out,"wake"))

    async def test_migrate_does_not_repeat_openings(self):
        db.write(self.out,"roster/old",dict(seat="teacher#1",role="teacher",address="teacher"))
        before=board.last_id(self.out)
        migrate_hybrid.migrate(self.out)
        self.assertNotIn("identity",db.read(self.out,"roster/old"))
        for i in range(2):
            migrate_hybrid.migrate(self.out,apply=True)
            net.opening(self.out,self.cfg)
        self.assertEqual(db.rows(self.out),[])
        self.assertEqual(board.last_id(self.out),before)
        self.assertFalse(self.runner.calls)

    async def test_cannot_withdraw_someone_elses_work(self):
        request=await self.send("summon researcher\nquestion: try")
        action, data=cmd.parse("withdraw "+request["id"])
        with self.assertRaises(ValueError):
            await actions.execute(self.out,self.cfg,dict(self.row,target="teacher"),action,data,"wrong")
        await self.send("withdraw "+request["id"])
        self.assertEqual(db.job(self.out,request["id"])["state"],"withdrawn")

    async def test_two_readers_have_separate_exposure(self):
        self.cfg["network"]={"readings":["original","history"]}
        board.post(self.out,"human","A past failure")
        net.opening(self.out,self.cfg)
        readers={r["target"]:r["data"] for r in db.rows(self.out)}
        self.assertNotIn("prior_work",readers["strategist_1"]["packet"])
        self.assertIn("A past failure",readers["strategist_2"]["packet"]["prior_work"])

    def test_scoped_evidence(self):
        db.write(self.out,"exposure",dict(independent=True))
        with patch("shared.knowledge.family",return_value=iter([Path("other"),self.out])):
            self.assertEqual(list(knowledge.visible(self.out)),[self.out.resolve()])
