"""Hybrid's proof so far, as Overview draws it. Disposable projects only."""
from pathlib import Path
import tempfile
import unittest

import constellation
from shared import lemma_bank
from store import assumptions, jobs as db, tracks


class ProofGraph(unittest.TestCase):
    def test_the_theorem_stands_on_what_implies_it_and_the_missing_steps_show(self):
        out = self.enterContext(tempfile.TemporaryDirectory())
        Path(out, "problem.tex").write_text("Every flat graph is 3-colorable.")
        self.assertEqual(constellation.graph_data(out)["clusters"], [])
        for title in ("Flows", "Cuts"):
            tracks.open_track(out, "strategist", title=title, target=title + " work", bridge="Implies the theorem", kill_condition="A gap")

        def lemma(text, depends=(), **more):
            item = lemma_bank.add(out, "detailed_verifier", text, 0, 0, 0, depends=list(depends))
            if more:
                lemma_bank.annotate(out, item["id"], **more)
            lemma_bank.independent_result(out, lemma_bank.get(out, item["id"]), "VERIFIED", "Checked.", "The proof.",
                                           {d: lemma_bank.get(out, d)["statement"] for d in depends})
            return item["id"]
        base = lemma("Bridgeless graphs flow.")
        top = lemma("Cubic graphs flow.", [base])
        stray = lemma("Trees have leaves.")
        unused = lemma("Paths have ends.")
        case = assumptions.record(out, "researcher_j1", "Every small cut splits.", why="A case.", track="T2")["id"]
        whole = lemma("If every small cut splits, the theorem holds.", [top], given=[case], whole=True)
        job = db.enqueue(out, "i", "investigation", "harness", dict(question="Q", track="T1"), target="researcher_j1")
        db.save(out, dict(job, state="done", banked=[base, top]))

        tracks.update_plan(out, "synthesizer", "synthesizer", "T1", f"{top}–{stray} settle cubic graphs. The first missing step is to split every vertex; then lift.")

        graph = constellation.graph_data(out)
        nodes = {n["id"]: n for n in graph["nodes"]}
        links = {tuple(l) for l in graph["links"]}
        # Two routes and a conditional whole proof each reach the theorem. What is needed together meets in one point first.
        self.assertEqual(links, {
            ("S:T1", "T"), (f"B:{top}", "&:S:T1"), (f"B:{stray}", "&:S:T1"), ("M:T1", "&:S:T1"), ("&:S:T1", "S:T1"), (f"B:{base}", f"B:{top}"),
            ("S:T2", "T"), ("M:T2", "&:S:T2"), (f"B:{case}", "&:S:T2"), ("&:S:T2", "S:T2"),
            (f"B:{whole}", "T"), (f"B:{top}", f"&:B:{whole}"), (f"B:{case}", f"&:B:{whole}"), (f"&:B:{whole}", f"B:{whole}")})
        self.assertEqual(nodes["M:T1"]["brief"], "split every vertex")
        self.assertEqual([nodes[i]["open"] for i in ("S:T1", "M:T1", f"B:{top}", f"B:{case}", f"B:{whole}")], [True, True, False, True, True])
        self.assertTrue(all(nodes[a]["level"] > nodes[b]["level"] for a, b in links))
        self.assertNotIn("B:" + unused, nodes)
        self.assertEqual(graph["unused"], 1)


if __name__ == "__main__":
    unittest.main()
