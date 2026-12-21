"""End-to-end Board routing with disposable projects and fake providers."""
import asyncio
import json
import os
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import server
from shared import agent_runner
from shared import board
import board_queue
from shared import decision_inbox
from shared import live_mail
from shared import model_runner
import projects
from shared import settings
from shared import subprojects
import telemetry



async def inbox(prompt, text):
    """The live inbox once it lists text: every working call reads its messages there."""
    path = Path(re.search(r"`([^`]*qed-turn-[^`/]+)/inbox\.json`",prompt)[1],"inbox.json")
    for _ in range(50):
        data = json.loads(path.read_text("utf8")) if path.exists() else {}
        if text in json.dumps(data.get("new", [])):
            return data
        await asyncio.sleep(.1)
    raise AssertionError(text+" never reached the inbox")

class Routing(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.out = str(self.root)
        (self.root/"problem.tex").write_text("Test theorem",encoding="utf8")
        self.cfg = settings.defaults()
        self.run = "launch"
        self.beat = dict(active=[],switch_run=self.run,decision_guidance=True)
        self.enterContext(patch.object(server,"_resolve_project",return_value=self.out))
        self.enterContext(patch.object(projects,"pid",return_value=os.getpid()))
        self.enterContext(patch.object(projects,"heartbeat",return_value=self.beat))
        self.enterContext(patch.object(projects,"config",return_value=self.cfg))
        self.enterContext(patch.dict(model_runner._HB,dir=self.out,switch_run=self.run))
        self.enterContext(patch.object(server.HUB,"broadcast",AsyncMock()))
        self.running = self.enterContext(patch.object(board_queue,"active",return_value=True))
        self.provider = self.enterContext(patch.object(model_runner,"run_model",AsyncMock(return_value="Reply")))

    async def send(self,text,to=None,brief=False):
        body = dict(id="project",text=text,to=to,force_board=brief)
        fn = server.api_board_ask if to and not brief else server.api_board_post
        response = await fn(SimpleNamespace(json=AsyncMock(return_value=body)))
        self.assertEqual(response.status_code,200,response.body)
        return json.loads(response.body)

    async def wait_reply(self):
        for _ in range(50):
            if not list(live_mail.active(self.out,self.run)):
                return
            await asyncio.sleep(.02)
        self.fail("reply did not finish")

    def listen(self, name, **job):
        return self.enterContext(live_mail.listen(dict(call_name=name,working_dir=self.out),job))

    def texts(self,file):
        return [x["text"] for x in subprojects.read_object(file)["messages"]]

    @staticmethod
    def answer(msg_id, text="Checked. Ask @teacher later."):
        return f"```board-post\nto: @human\ntype: answer\nreply_to: {msg_id}\n{text}\n```"

    async def test_broadcast_answers_thread_once_each_and_resume_tools(self):
        names = ["key_prover_a1_r1_p1", "key_prover_a2_r1_p1"]
        ready = asyncio.Event()
        entered = set()
        message = {}
        async def runner(**kw):
            name = kw["call_name"]
            first = name not in entered
            if first:
                entered.add(name)
                if len(entered) == 2:
                    message.update(await self.send("@key_prover Check this"))
                    ready.set()
                await asyncio.wait_for(ready.wait(), 5)
            else:
                self.assertIn("inbox.json",kw["prompt"])  # one inbox: the mailbox, not board/live
                self.assertNotIn("board/live",kw["prompt"])
            work = "```qed-python\n2+2\n```" if first else "Proof text"
            response = self.answer(message["id"]) + "\n" + work
            model_runner._ingest_board_from_call(self.out, name, response)
            return response
        with agent_runner.use(runner):
            results = await asyncio.gather(*(agent_runner.call({}, "Work", self.out, self.cfg, call_name=n)
                                             for n in names))
        self.assertEqual(results,["Proof text","Proof text"])
        replies = board.read_all(self.out)[1:]
        self.assertEqual(len(replies),2)
        self.assertEqual({m["from"] for m in replies},set(names))
        for reply in replies:
            self.assertEqual(reply["to"],["human"])
            self.assertEqual(reply["reply_to"],message["id"])
            self.assertTrue(reply["context"]["live_chat"])
            self.assertEqual(reply["text"],"Checked. Ask @teacher later.")
        self.provider.assert_not_called()

    async def test_hybrid_answer_uses_board_number_and_preserves_action(self):
        from modes.tight import hybrid_chair
        board.post(self.out,"teacher","Earlier event",to=["human"])
        decision_inbox.start(self.out,3,self.run)
        action = '{"action":"summon","to":"key_prover"}'
        async def runner(**kw):
            self.assertIn("board_id",kw["prompt"])
            msg = await self.send("@orchestrator Update?")
            self.assertEqual(msg["id"],2)
            return self.answer(1,"Wrong local ID") + "\n" + self.answer(2) + "\n" + action
        cfg = dict(self.cfg,harness=dict(self.cfg.get("harness") or {},mode="hybrid"))
        with agent_runner.use(runner):
            result = await hybrid_chair.work(self.out,cfg,None,"strategist","strategist",3,"Decide","Decision")
        self.assertEqual(result,action)
        self.assertTrue(decision_inbox.view(self.out,3)["messages"][0]["acknowledged"])
        feed = board.read_all(self.out)
        self.assertEqual(len(feed),3)
        self.assertEqual((feed[-1]["from"],feed[-1]["reply_to"]),("strategist",2))

    async def test_interim_reply_continues_same_assignment_and_ignores_unrelated_thread(self):
        other = board.post(self.out,"human","Elsewhere",to=["teacher"])
        calls = []
        async def runner(**kw):
            calls.append(kw["call_name"])
            if len(calls)==1:
                msg = await self.send("@detail_prover Update?")
                return self.answer(other["id"])+"\n"+self.answer(msg["id"])
            self.assertIn("Board replies recorded",kw["prompt"])
            return "Done"
        with agent_runner.use(runner):
            result = await agent_runner.call({}, "Work",self.out,self.cfg,call_name="detail_prover_a2_r1_p1")
        self.assertEqual(result,"Done")
        self.assertEqual(calls,["detail_prover_a2_r1_p1"]*2)
        self.assertEqual([m["reply_to"] for m in board.read_all(self.out) if m["type"]=="answer"],[2])
        self.provider.assert_not_called()

    async def test_main_box_and_board_multicast_only_to_active_instances(self):
        a = self.listen("key_prover_a1_r1_p1")
        b = self.listen("hybrid_key_prover_j4_b1_4",handle="key_prover",address="key_prover_j4_b1")
        c = self.listen("detail_prover_a2_r1_p1")
        first = await self.send("Consider parity @key_prover")
        self.assertEqual(first["delivered"],2)
        self.assertEqual(set(first["to"]),{"key_prover_a1_r1_p1","key_prover_j4_b1"})
        second = await self.send("@key_prover_j4_b1 only",["teacher"])
        self.assertEqual(second["delivered"],1)
        self.assertEqual(self.texts(a),["Consider parity @key_prover"])
        self.assertEqual(self.texts(b),["Consider parity @key_prover","@key_prover_j4_b1 only"])
        self.assertEqual(self.texts(c),[])
        self.assertEqual((await self.send("Both",["key_prover"]))["delivered"],2)
        self.assertEqual((await self.send("@provers @key_prover_a1_r1_p1 overlap"))["delivered"],3)
        self.assertEqual(len(self.texts(a)),3)
        self.assertEqual((await self.send("@key_prover save for later",["teacher"],True))["mode"],"board")
        self.assertEqual(len(self.texts(a)),3)
        self.provider.assert_not_called()

    async def test_exact_idle_target_and_rapid_followup_do_not_clone(self):
        other = self.listen("detail_prover_a2_r1_p1")
        started, release = asyncio.Event(), asyncio.Event()
        async def reply(*args, **kw):
            started.set()
            await release.wait()
            return "Answer"
        self.provider.side_effect = reply
        addr="detail_prover_a1_r1_p1"
        try:
            first = await self.send("First", [addr])
            self.assertEqual(first["prompted"],[addr])
            second = await self.send("@"+addr+" Follow-up")
            self.assertEqual(second["delivered"],1)
            await asyncio.wait_for(started.wait(), 4)
            third = await self.send("All active",["detail_prover"])
            self.assertEqual(third["delivered"],2)
            self.assertEqual(self.texts(other),["All active"])
            self.assertEqual(self.provider.await_count,1)
            prompt=self.provider.await_args.args[1]
            file=self.root/re.search(r"board/live/[a-f0-9]{32}\.json",prompt)[0]
            self.assertEqual(self.texts(file),["@"+addr+" Follow-up","All active"])
        finally:
            release.set()
            await asyncio.sleep(.1)
        self.assertEqual(board.read_all(self.out)[-1]["from"],addr)
        self.assertFalse(file.exists())

    async def test_idle_role_prompts_one_without_starting_other_assignments(self):
        board.post(self.out,"human","Prior note",to=["key_prover_a3_r1_p1","key_prover_a4_r1_p1"])
        first = await self.send("@key_prover Try parity")
        self.assertEqual(first["prompted"],["key_prover"])
        await self.wait_reply()
        self.assertEqual(self.provider.await_count,1)
        self.assertEqual(board.read_all(self.out)[-1]["from"],"key_prover")

    async def test_chat_answers_original_and_follow_up_in_one_turn(self):
        async def reply(*args, **kwargs):
            first = board.read_all(self.out)[0]
            second = await self.send("@key_prover_j3 Also check the sign")
            self.assertEqual(second["delivered"],1)
            return self.answer(second["id"],"Negative") + "\n" + self.answer(first["id"],"Odd")
        self.provider.side_effect = reply
        await self.send("@key_prover_j3 Parity?")
        await self.wait_reply()
        self.assertEqual(self.provider.await_count,1)
        answers = [(m["reply_to"],m["text"]) for m in board.read_all(self.out) if m["type"]=="answer"]
        self.assertCountEqual(answers,[(1,"Odd"),(2,"Negative")])
        question = board.post(self.out,"teacher","Can you clarify?",to=["human"],type="question")
        pending = [i["msg_id"] for i in telemetry.inbox_items(self.out) if i["kind"] == "question"]
        self.assertEqual(pending,[question["id"]])

    async def test_overlapping_idle_tags_and_unknown_address(self):
        text = "@provers @detail_prover @detail_prover_j1 check"
        result = await self.send(text)
        self.assertEqual(result["prompted"], ["detail_prover_j1"])
        await self.wait_reply()
        self.running.return_value = False
        await self.send(text)
        self.assertEqual([m["target"] for m in board_queue.pending(self.out)], ["detail_prover_j1"])
        for handler in (server.api_board_post, server.api_board_ask):
            req = SimpleNamespace(json=AsyncMock(return_value=dict(id="project",text="@detail_prover_j0 check")))
            self.assertEqual((await handler(req)).status_code,400)
        self.assertEqual(self.provider.await_count,1)

    async def test_nested_workspace_and_resumed_call(self):
        work = self.root/"loose"/"main"/"tight"/("1"*20)
        work.mkdir(parents=True)
        name = "key_prover_a1_r1_p1"
        keys = []
        async def runner(**kwargs):
            prompt = kwargs["prompt"]
            keys.append(model_runner._resume_key(name,prompt,None))
            self.assertNotIn("board/live",prompt)
            self.assertEqual((await self.send("@key_prover New note"))["delivered"],1)
            self.assertIn("New note",json.dumps((await inbox(prompt,"New note"))["new"]))
            resumed = model_runner._resume_text(prompt,False,"some-session",None)
            self.assertIn(re.search(r"`([^`]*)/inbox\.json`",prompt)[1],resumed)
            return "Done"
        with agent_runner.use(runner):
            for _ in range(2):
                await agent_runner.call({}, "Work",str(work),self.cfg,call_name=name)
        self.assertEqual(keys[0],keys[1])
        self.assertIsNone(live_mail.CURRENT.get())
        self.assertFalse(list(self.root.rglob("board/live/*.json")))

    async def test_active_assignment_reads_message_on_tool_return(self):
        calls = []
        async def runner(**kwargs):
            calls.append(kwargs)
            if len(calls)==1:
                self.assertIn("inbox.json",kwargs["prompt"])
                response = await self.send("@key_prover Count odd cases")
                self.assertEqual(response["delivered"],1)
                return "```qed-python\n2+2\n```"
            calls[-1]["inbox"] = await inbox(kwargs["prompt"],"Count odd cases")
            return "Done"
        with agent_runner.use(runner):
            result = await agent_runner.call({}, "Work",self.out,self.cfg,call_name="key_prover_a1_r1_p1")
        self.assertEqual(result,"Done")
        self.assertIn("Count odd cases",json.dumps(calls[1]["inbox"]["new"]))
        self.assertEqual(list(live_mail.active(self.out,self.run)),[])
        self.provider.assert_not_called()

    async def test_orchestrator_private_and_legacy(self):
        self.beat["active"]=[dict(call="hybrid_strategist_3",activity=dict(mode="hybrid",handle="strategist")),
                             dict(call="private_teacher_3",activity=dict(handle="teacher"))]
        decision_inbox.start(self.out,3,self.run)
        response = await self.send("@orchestrator Delegate")
        self.assertEqual(response["delivered"],1)
        self.assertEqual(decision_inbox.view(self.out,3)["messages"][0]["text"],"@orchestrator Delegate")
        self.assertEqual((await self.send("@teacher Inspect"))["deferred"],["teacher"])
        self.beat["active"].append(dict(call="exchange_interview_t1",activity=dict(
            handle="key_prover",address="key_prover_j1",mode="interview")))
        self.assertEqual((await self.send("@key_prover_j1 Inspect"))["deferred"],["key_prover_j1"])
        with patch.dict(self.beat,active=[]):
            self.assertEqual((await self.send("@orchestrator Mid-tool"))["delivered"],1)
            self.assertEqual(len(decision_inbox.view(self.out,3)["messages"]),2)
        self.beat["decision_guidance"]=False
        self.assertEqual((await self.send("Old runner",["strategist"]))["deferred"],["strategist"])
        self.provider.assert_not_called()

    async def test_stopped_and_stale(self):
        self.running.return_value=False
        first = await self.send("@key_prover Try parity")
        self.assertEqual(first["mode"],"queued")
        self.assertEqual(len(board_queue.pending(self.out)),1)
        self.assertFalse(board.read_all(self.out))
        self.provider.assert_not_called()
        self.running.return_value=True
        old = live_mail.register(self.out,"previous","key_prover")
        self.assertEqual((await self.send("@key_prover Check"))["prompted"],["key_prover"])
        await self.wait_reply()
        self.assertEqual(self.texts(old),[])
