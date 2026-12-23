"""Tests for bounded arXiv/PDF paper_reader, role gating, and executable Python check: inside verify."""
from __future__ import annotations

import asyncio
import io
from pathlib import Path
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import AsyncMock, patch
import zlib

CODE = Path(__file__).resolve().parents[1]
if str(CODE) not in sys.path:
    sys.path.insert(0, str(CODE))

from hybrid import actions, commands, review
from hybrid import paper_reader
from shared import lemma_bank as bank
from store import jobs as db


def _cfg():
    return {
        "decomposition": {
            "strategist": {"enabled": True},
            "research": {"chair_led": True, "hybrid": True, "adversarial": True},
            "lemma_bank": {"enabled": True, "independent_verify": True},
            "parallel": {"max_concurrent_agents": 4},
        }
    }


class PaperReaderTests(unittest.TestCase):
    def test_parse_arxiv_id_variants(self):
        self.assertEqual(paper_reader.parse_arxiv_id("arxiv:2401.12345v2"), "2401.12345v2")
        self.assertEqual(paper_reader.parse_arxiv_id("https://arxiv.org/abs/2401.12345"), "2401.12345")
        self.assertEqual(paper_reader.parse_arxiv_id("https://arxiv.org/pdf/math/0401234.pdf"), "math/0401234")
        self.assertEqual(paper_reader.parse_arxiv_id("https://example.com/paper.pdf"), "")

    def test_ssrf_blocks_http_and_local_addresses(self):
        with self.assertRaises(ValueError):
            paper_reader._validate_public_https("http://arxiv.org/abs/2401.12345")
        with self.assertRaises(ValueError):
            paper_reader._validate_public_https("https://localhost/secret")
        with self.assertRaises(ValueError):
            paper_reader._validate_public_https("https://127.0.0.1/secret")

    def test_extract_tex_html_and_pdf_fallback(self):
        buf = io.BytesIO()
        with tarfile.open(fileobj=buf, mode="w:gz") as tf:
            tex = b"\\documentclass{article}\\begin{document}\\section{Main}Theorem 1: Every bridgeless cubic planar graph...\\end{document}"
            info = tarfile.TarInfo("main.tex")
            info.size = len(tex)
            tf.addfile(info, io.BytesIO(tex))
        extracted_tex = paper_reader.extract_tex_source(buf.getvalue())
        self.assertIn("Theorem 1: Every bridgeless cubic planar graph", extracted_tex)

        html = b"<html><head><style>body{}</style></head><body><h1>Theorem 2</h1><p>Cyclic 5-connectivity holds.</p></body></html>"
        extracted_html = paper_reader.extract_html_text(html)
        self.assertIn("Theorem 2", extracted_html)
        self.assertIn("Cyclic 5-connectivity holds.", extracted_html)
        self.assertNotIn("body{}", extracted_html)

        stream = zlib.compress(b"BT /F1 12 Tf (Lemma 4.1: No odd cycle survives.) Tj ET")
        pdf = b"%PDF-1.4\n1 0 obj\n<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream\nendobj\n%%EOF"
        extracted_pdf = paper_reader.extract_pdf_text(pdf)
        self.assertIn("Lemma 4.1: No odd cycle survives.", extracted_pdf)

    def test_read_paper_caches_and_supports_find_and_role_gating(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out / "problem.tex").write_text("Test theorem\n", "utf8")
            db.write(out, "sitting", dict(number=1, serial=1, cursor=0, mode="hybrid"))
            cfg = _cfg()

            atom_xml = (
                b'<feed xmlns="http://www.w3.org/2005/Atom"><entry>'
                b"<id>http://arxiv.org/abs/2401.99999v1</id>"
                b"<title>Discharging and Reducibility</title>"
                b"<summary>Short abstract.</summary>"
                b"<published>2024-01-15T00:00:00Z</published>"
                b"<author><name>A. Author</name></author>"
                b"</entry></feed>"
            )
            html_body = (
                b"<html><body><h1>Discharging and Reducibility</h1><p>"
                + (b"Intro text. " * 25)
                + b"Theorem 3.2: Every minimal counterexample is cyclically 5-edge-connected.</p></body></html>"
            )

            def fake_fetch(url, max_bytes=paper_reader.MAX_BYTES):
                if "export.arxiv.org/api/query" in url:
                    return atom_xml, "application/atom+xml"
                if "arxiv.org/html/" in url:
                    return html_body, "text/html"
                raise ValueError("unexpected url: " + url)

            researcher = dict(id="I_r", role="researcher", target="researcher_j1", seat="researcher#1", line="l1", data={})
            orchestrator = dict(id="I_o", role="strategist", target="strategist", seat="strategist#1", line="l0", data={})

            with patch.object(paper_reader, "_fetch_bytes", side_effect=fake_fetch) as m_fetch:
                verb, parsed = commands.parse("paper arxiv:2401.99999")
                res1, again = asyncio.run(actions.execute(out, cfg, researcher, verb, parsed, "s/1"))
                self.assertTrue(again)
                self.assertFalse(res1["cached"])
                self.assertEqual(res1["format"], "arxiv-html")
                self.assertIn("Theorem 3.2", res1["text"])

                # Second call with --find hits cache (no extra network calls)
                calls_before = m_fetch.call_count
                verb, parsed = commands.parse('paper arxiv:2401.99999 --find "Theorem 3.2"')
                res2, _ = asyncio.run(actions.execute(out, cfg, researcher, verb, parsed, "s/2"))
                self.assertTrue(res2["cached"])
                self.assertEqual(m_fetch.call_count, calls_before)
                self.assertEqual(len(res2["matches"]), 1)
                self.assertIn("cyclically 5-edge-connected", res2["matches"][0]["excerpt"])

                # Coordinators stay tool-free / no-search
                with self.assertRaisesRegex(ValueError, "Only working explorers"):
                    asyncio.run(actions.execute(out, cfg, orchestrator, verb, parsed, "s/3"))


class ExecutableVerifyCheckTests(unittest.TestCase):
    def test_verify_fails_fast_when_python_check_raises(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            cfg = _cfg()
            verb, parsed = commands.parse(
                "verify\n"
                "statement: 2 + 2 = 5.\n"
                "proof: Trivial arithmetic.\n"
                "check:\n"
                "assert 2 + 2 == 5, 'arithmetic mismatch'\n"
            )
            self.assertEqual(verb, "verify")
            with patch("shared.private_review.check_claim", new=AsyncMock(return_value=("VERIFIED", "ok"))) as referee:
                res = asyncio.run(review.verify_claim(out, cfg, None, parsed))
                self.assertEqual(res["verdict"], "UNRESOLVED")
                self.assertEqual(res["status"], "failed_check")
                self.assertIn("arithmetic mismatch", res["reason"])
                self.assertFalse(res["check"]["ok"])
                referee.assert_not_awaited()

    def test_verify_runs_passing_python_check_and_passes_certified_output_to_referee(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            cfg = _cfg()
            verb, parsed = commands.parse(
                "verify\n"
                "statement: K_4 has 6 edges and is 3-regular.\n"
                "proof: Complete graph on 4 vertices has 4*3/2 = 6 edges.\n"
                "check:\n"
                "edges = [(i, j) for i in range(4) for j in range(i + 1, 4)]\n"
                "assert len(edges) == 6\n"
                "for v in range(4):\n"
                "    assert sum(1 for a, b in edges if a == v or b == v) == 3\n"
                "print('K4_OK', len(edges))\n"
            )
            with patch("shared.private_review.check_claim", new=AsyncMock(return_value=("VERIFIED", "Script matches statement."))) as referee:
                res = asyncio.run(review.verify_claim(out, cfg, None, parsed))
                self.assertEqual(res["verdict"], "VERIFIED")
                self.assertEqual(res["status"], "verified")
                self.assertTrue(res["check"]["ok"])
                self.assertIn("K4_OK 6", res["check"]["output"])
                referee.assert_awaited_once()
                passed_evidence = referee.await_args.args[4]
                self.assertIn("HARNESS-EXECUTED PYTHON CHECK — PASSED IN ISOLATED SANDBOX", passed_evidence)
                self.assertIn("K4_OK 6", passed_evidence)


class ConflictingLemmasTests(unittest.TestCase):
    """Two verified results that cannot both be right go back to blind Referees."""

    def setUp(self):
        self.out = self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True))
        self.wrong = self.lemma("The witness blocks y.")
        self.right = self.lemma("The witness extends with y=1.")
        self.child = self.lemma("So the route is closed.", self.wrong)

    def lemma(self, statement, *depends):
        item = bank.add(self.out, "referee", statement, 0, 0, 0, scope="general", depends=list(depends))
        deps = {d: bank.get(self.out, d)["statement"] for d in depends}
        self.assertTrue(bank.independent_result(self.out, item, "VERIFIED", "ok", "Argument: " + statement, deps))
        return item["id"]

    def status(self, *ids):
        return [bank.get(self.out, i)["status"] for i in ids]

    def reread(self, verdicts, ids=None, during=lambda: None):
        async def check(out, cfg, tracker, statement, evidence, deps):
            during()
            return verdicts.get(statement, ("VERIFIED", "It holds."))

        _, data = commands.parse("verify %s --against %s" % (ids or (self.wrong, self.right)))
        with patch("shared.private_review.check_claim", new=AsyncMock(side_effect=check)) as referee:
            return asyncio.run(review.verify_claim(self.out, _cfg(), None, data)), referee

    def test_the_faulty_one_falls_with_what_rests_on_it(self):
        fault = {"The witness blocks y.": ("INSUFFICIENT", "One repeated colour leaves two free.")}
        result, referee = self.reread(fault)
        self.assertEqual(self.status(self.wrong, self.right, self.child), ["proposed", "verified", "proposed"])
        self.assertIn("leaves two free", bank.get(self.out, self.wrong)["note"])
        self.assertEqual(result["status"], {self.wrong: "proposed", self.right: "verified"})
        read = {c.args[3]: c.args[4] for c in referee.await_args_list}
        self.assertIn("Argument: The witness extends", read["The witness blocks y."])
        self.assertIn("Argument: The witness blocks", read["The witness extends with y=1."])

    def test_a_disproof_refutes(self):
        self.reread({"The witness blocks y.": ("REFUTED", "y=1 works.")})
        self.assertEqual(self.status(self.wrong, self.right), ["refuted", "verified"])

    def test_reworded_witness_gets_its_own_review_and_reopens_question(self):
        from store import questions
        alias = self.lemma("No colour remains at the final vertex.")
        unrelated = self.lemma("Another witness blocks only green.")
        child = self.lemma("The alternative is impossible.", alias)
        questions.add(self.out, "researcher_j1", "Can we extend?")
        questions.curate(self.out, "synthesizer", "synthesizer", "Q1", "resolved", alias, "Obstruction.")
        with patch("shared.private_review.ask", new=AsyncMock(return_value={"matches":[alias, unrelated]})) as match:
            result, referee = self.reread({"The witness blocks y.": ("INSUFFICIENT","The witness extends."),
                "No colour remains at the final vertex.": ("INSUFFICIENT","Two choices survive.")})
        self.assertEqual(set(match.await_args.args[-1]["witness_candidates"]), {alias, unrelated, child})
        self.assertEqual(referee.await_count,4)
        self.assertEqual(self.status(alias, unrelated, child), ["proposed","verified","proposed"])
        self.assertEqual(questions.all_questions(self.out)[0]["status"], "reopened")
        self.assertEqual(result["status"][alias], "proposed")

    def test_screening_packet_has_no_authority_and_isolated_reviewer_can_abstain(self):
        from shared import agent_runner
        alias = self.lemma("The last vertex is blocked.")
        def reply(call):
            prompt = call["prompt"]
            if "witness_candidates" in prompt:
                return '{"matches":["' + alias + '"],"verdict":"REFUTED"}'
            if '"statement": "The last vertex is blocked."' in prompt:
                self.assertNotIn("unique screening clue", prompt)
                return '{"reason":"Cannot tell."}'
            if '"statement": "The witness blocks y."' in prompt:
                return '{"verdict":"INSUFFICIENT","reason":"unique screening clue"}'
            return '{"verdict":"VERIFIED","reason":"Extends."}'
        runner = agent_runner.Scripted({"private_lemma": reply})
        with agent_runner.use(runner):
            result = asyncio.run(review.reexamine(self.out, _cfg(), None, [self.wrong, self.right]))
        self.assertEqual(len(runner.calls), 4)
        self.assertEqual(result["pending_review"], [alias])
        self.assertEqual(self.status(alias, self.wrong), ["verified", "proposed"])

    def test_two_results_that_both_hold_are_read_once(self):
        self.assertEqual(self.reread({})[1].await_count, 2)
        result, referee = self.reread({}, (self.right, self.wrong))
        referee.assert_not_awaited()
        self.assertIn("Nothing has changed", result["notice"])
        self.assertEqual(self.status(self.wrong, self.right, self.child), ["verified"] * 3)

    def test_a_silent_referee_or_a_changed_result_moves_nothing(self):
        silent = {"The witness blocks y.": ("INSUFFICIENT", "No usable verdict.")}
        self.assertEqual(self.reread(silent)[0]["verdict"], "UNRESOLVED")
        self.assertEqual(self.status(self.wrong, self.right), ["verified"] * 2)
        moved = lambda: bank.set_status(self.out, self.right, "refuted")
        self.assertEqual(self.reread({"The witness blocks y.": ("REFUTED", "x")}, during=moved)[0]["verdict"], "UNRESOLVED")
        self.assertEqual(self.status(self.wrong), ["verified"])

    def test_only_two_verified_results_can_conflict(self):
        open_claim = bank.add(self.out, "referee", "An unchecked objection.", 0, 0, 0, scope="general")["id"]
        for ids in ((self.wrong, open_claim), (self.wrong, self.wrong), (self.wrong, "L99")):
            with self.assertRaisesRegex(ValueError, "two different verified"):
                self.reread({}, ids)


if __name__ == "__main__":
    unittest.main()
