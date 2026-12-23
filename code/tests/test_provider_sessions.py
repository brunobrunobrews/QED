"""Offline tests exercise the real dispatch and CLI adapters without spending quota."""
import asyncio
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from shared import agent_runner
from shared import model_runner as mr
from shared import provider_sessions as sessions


class Sessions(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.root / "problem.tex").write_text("Goal", encoding="utf8")
        self.enterContext(patch.dict(mr._HB, dir=str(self.root), switch_run=None))
        self.enterContext(patch.object(mr,"_spawn_cli",side_effect=self.claude))
        self.enterContext(patch.object(mr,"run_codex_cli",side_effect=self.cli))
        self.enterContext(patch.object(mr,"run_gemini_cli",side_effect=self.cli))
        self.calls = []
        self.failure = ""

    def claude(self, cmd, **kw):
        proc = Mock(returncode=0)
        def communicate(input,timeout):
            resume = cmd[cmd.index("--resume")+1] if "--resume" in cmd else ""
            sid = resume or cmd[cmd.index("--session-id")+1]
            self.calls.append((resume,sid,input))
            if self.failure:
                proc.returncode = 1
                self.failure, reason = "", self.failure
                return "", reason
            return json.dumps({"result":"Done","session_id":sid}), ""
        proc.communicate.side_effect = communicate
        return proc

    def cli(self, prompt, cfg, cwd, timeout, resume, on_id):
        sid = resume or "session-"+str(len(self.calls)+1)
        self.calls.append((resume,sid,prompt))
        if self.failure:
            self.failure, reason = "", self.failure
            return subprocess.CompletedProcess([],1,"",reason)
        if on_id:
            on_id(sid)
        if cfg.get("cli_path")=="codex":
            data={"type":"item.completed","item":{"type":"agent_message","text":"Done"}}
        else:
            data={"response":"Done","session_id":sid}
        return subprocess.CompletedProcess([],0,json.dumps(data),"")

    async def call(self,name,question="Question",provider="codex",model="astra",root=None,**kw):
        config = {provider:dict(cli_path=provider,model=model)}
        if provider=="agy":
            provider="gemini"
            config={provider:config["agy"]}
        return await mr.run_model(provider,question,str(root or self.root),config,call_name=name,
                                  claude_opts=config[provider] if provider=="claude" else None,**kw)

    async def test_edited_standing_questions_arrive_in_a_warm_session(self):
        from hybrid import commands as hybrid_commands
        from shared import prompt_text
        with agent_runner.activity(handle="teacher", address="teacher"):
            async def send(n):
                text = hybrid_commands.assemble("teacher", f"Update {n}", {"theorem": "Goal"}, "")
                await self.call(f"turn_teacher_{n}", text)
                return self.calls[-1][2]

            original = prompt_text.standing("teacher")
            self.assertEqual((await send(1)).count(original), 1)
            self.assertNotIn(original, await send(2))
            with patch.object(prompt_text, "standing", return_value=original + "\nWhat changed today?"):
                self.assertEqual((await send(3)).count("What changed today?"), 1)
            self.assertEqual(self.calls[0][1], self.calls[-1][0])

    async def test_dynamic_effort_resumes_the_same_watcher(self):
        role=dict(provider="codex",model="gpt-6.3-astra",reasoning_effort="xhigh")
        cfg=dict(codex=dict(cli_path="codex",model=role["model"]))
        for n,(level,expect) in enumerate([("routine","medium"),("deep","high"),("","xhigh")]):
            with agent_runner.activity(handle="teacher", address="teacher", watch_level=level):
                await mr.run_model_for_agent(role,"Check "+str(n),str(self.root),cfg,call_name="turn_teacher_"+str(n))
                self.assertEqual(mr.run_codex_cli.call_args.args[1]["reasoning_effort"],expect)
                self.assertEqual(self.calls[-1][0],self.calls[0][1] if n else "")

    async def test_providers_and_conversation_vs_interruption(self):
        for provider in ("claude","codex","gemini","agy"):
            with self.subTest(provider=provider),agent_runner.activity(handle="teacher",address="teacher"):
                await self.call("hybrid_teacher_2","First",provider)
                self.assertEqual(self.calls[-1][0],"")
                question = "Whose interpretation or dissent is missing?"
                if provider == "claude":
                    self.assertIn(question, " ".join(mr._spawn_cli.call_args.args[0]))
                else:
                    self.assertIn(question, self.calls[-1][2])
                sid=self.calls[-1][1]
                self.assertFalse(mr._resume_load())
                with patch.dict(mr._HB,switch_run="after-continue"):
                    await self.call("hybrid_teacher_7","Next question",provider)
                self.assertEqual(self.calls[-1][:2], (sid, sid))
                followup = self.calls[-1][2]
                self.assertNotIn(question, followup)
                self.assertEqual(followup.split("# Assigned task\n\n")[-1], "Next question")
                self.failure="No conversation found for "+sid
                await self.call("hybrid_teacher_8","New evidence",provider)
                self.assertEqual(self.calls[-2][0],sid)
                self.assertEqual(self.calls[-1][0],"")
                self.assertIn("New evidence",self.calls[-1][2])
                if provider != "claude":
                    self.assertIn(question, self.calls[-1][2])
                fresh=self.calls[-1][1]
                self.assertNotEqual(fresh,sid)
                await self.call("hybrid_teacher_9","Continue",provider)
                self.assertEqual(self.calls[-1][0],fresh)

    async def test_tight_lines_and_models(self):
        await self.call("key_prover_a1_r1_p1")
        sid=self.calls[-1][1]
        await self.call("key_prover_a1_r2_p2","revision")
        self.assertEqual(self.calls[-1][0],sid)
        for name in ("detail_prover_a1_r1_p1","key_prover_a2_r1_p1","decomposer_initial"):
            await self.call(name)
            self.assertFalse(self.calls[-1][0])
        await self.call("key_prover_a1_r2_p3",model="different")
        self.assertFalse(self.calls[-1][0])
        await self.call("key_prover_a1_r2_p4")
        self.assertFalse(self.calls[-1][0])
        (self.root/"problem.tex").write_text("New theorem")
        await self.call("key_prover_a1_r2_p5")
        self.assertFalse(self.calls[-1][0])

    async def test_loose_checkpoint_and_round(self):
        for provider in ("codex","claude","gemini"):
            state={}
            for rnd in (1,2):
                await mr.run_model_for_agent({"provider":provider,"model":"model"},f"round {rnd}",
                    str(self.root),{provider:dict(cli_path=provider)},call_name=f"loose_prover_main_r{rnd}",
                    loose_session=state.copy() if rnd==2 else state)
            self.assertEqual(self.calls[-1][0],state["session_id"])
            self.assertIn("round 2",self.calls[-1][2])
            self.assertFalse(self.calls[-2][0])

    async def test_restricted_and_independent_sessions(self):
        with sessions.restricted(self.root,"teacher") as tmp:
            await self.call("private_teacher_123",root=tmp)
        with sessions.restricted(self.root,"teacher") as tmp:
            await self.call("exchange_interview_1",root=tmp)
        self.assertEqual(self.calls[-1][0],self.calls[-2][1])
        with sessions.restricted(self.root,"strategist_1",isolated=True) as tmp:
            for _ in range(2):
                await self.call("private_idea1_x",root=tmp)
                self.assertFalse(self.calls[-1][0])
        for name in ("strategy_judge_a1_ST1", "proof_verify_structural", "proof_verify_detailed_escalated","verify_writeup_1",
                     "easy_path_verify","private_lemma_123","private_critic_1","loose_verifier_main_r1"):
            for _ in range(2):
                await self.call(name)
                self.assertFalse(self.calls[-1][0],name)

    async def test_context_is_compact_only_for_matching_session(self):
        with agent_runner.activity(handle="key_prover",address="key_prover_j1"):
            def prompt(mail,question="New question"):
                return ('# The question\n'+question+'\n\n## Theorem\nProof\n\n## Prior\nold\n'
                        '\n# What answers it and when to stop\nReference\nThe live inbox is '+mail)
            await self.call("hybrid_key_prover_j1_1",prompt("a"))
            await self.call("hybrid_key_prover_j1_2",prompt("b","Next question"))
            self.assertNotIn("old",self.calls[-1][2])
            self.assertNotIn("Reference",self.calls[-1][2])
            self.assertIn("Next question",self.calls[-1][2])
            self.assertIn("not repeated: Shared guidance; Standing questions; Assigned task; Theorem; Prior; What answers it",self.calls[-1][2])
            self.assertTrue(self.calls[-1][2].endswith("b"))
            self.failure="Session not found"
            await self.call("hybrid_key_prover_j1_3",prompt("c"))
            self.assertIn("Proof",self.calls[-1][2])
            self.assertIn("old",self.calls[-1][2])
        with agent_runner.activity(handle="key_prover",address="key_prover_j2"):
            await self.call("hybrid_key_prover_j2_2",prompt("d"))
            self.assertFalse(self.calls[-1][0])

    async def test_updated_live_notice_does_not_resend_the_command_reference(self):
        from shared import prompt_text
        with agent_runner.activity(handle="strategist",address="strategist"):
            for i in (1, 2):
                notice = prompt_text.load("shared/investigations#mailbox",file=f".qed-message-{i:032d}.md")
                await self.call(f"turn_strategist_{i}",f"# The question\nTurn {i}\n\n# Reference\nStable command catalogue\n\n" + notice)
            self.assertIn("Stable command catalogue",self.calls[-2][2])
            self.assertNotIn("Stable command catalogue",self.calls[-1][2])
            self.assertIn(f".qed-message-{2:032d}.md",self.calls[-1][2])

    async def test_legacy_loose_and_manual_rewind(self):
        for provider in ("codex","gemini","claude"):
            root=self.root/provider
            root.mkdir()
            old=dict(session_id="existing",session_provider=provider,session_model="astra",session_started=True)
            await self.call("loose_prover_main_r2",root=root,provider=provider,progress_session=old)
            self.assertEqual(self.calls[-1][0],"existing")
            sessions.rewind(root)
            await self.call("loose_prover_main_r2",root=root,provider=provider,progress_session=old)
            self.assertFalse(self.calls[-1][0])

    async def test_distinct_seats_helpers_branches_and_forks(self):
        import shutil
        await self.call("strategist_1_map_ideate")
        await self.call("strategist_2_map_ideate")
        self.assertFalse(self.calls[-1][0])
        await self.call("strategist_1_map_critique")
        self.assertEqual(self.calls[-1][0],self.calls[0][1])
        for helper in ("one","two","one"):
            with agent_runner.activity(helper_id=helper):
                await self.call("key_prover_a1_r1_p1_subagent")
        self.assertFalse(self.calls[-2][0])
        self.assertEqual(self.calls[-1][0],self.calls[-3][1])
        for branch in ("one","two","one"):
            with patch.object(mr, "branch",return_value=branch):
                await self.call("decomposer_revise")
        self.assertFalse(self.calls[-2][0])
        self.assertEqual(self.calls[-1][0],self.calls[-3][1])
        fork=Path(self.enterContext(tempfile.TemporaryDirectory()))
        shutil.copytree(self.root,fork,dirs_exist_ok=True)
        await self.call("strategist_1_map_critique",root=fork)
        self.assertFalse(self.calls[-1][0])

    async def test_single_writer(self):
        await asyncio.gather(*(self.call("strategist_chair_map",str(i)) for i in range(3)))
        self.assertEqual(len(set(sid for _,sid,_ in self.calls)),1)
        self.assertEqual(sum(not previous for previous,_,_ in self.calls),1)

    async def test_quota_is_not_a_fresh_start(self):
        await self.call("decomposer_initial")
        self.failure="Quota exceeded, session unavailable"
        with self.assertRaises(mr.ModelRunnerError):
            await self.call("decomposer_rewrite","new plan")
        self.assertEqual(len(self.calls),2)
