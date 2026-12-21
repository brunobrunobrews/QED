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
                with self.assertRaisesRegex(ValueError, "Only working researchers"):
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


if __name__ == "__main__":
    unittest.main()
