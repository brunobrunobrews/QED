"""Architecture invariants: enforces the strict 4-layer DAG (store <- kernel <- hybrid <- ui)
and prevents Tight/Loose or circular-import entanglement from creeping back into Hybrid."""
from __future__ import annotations

import ast
from graphlib import CycleError, TopologicalSorter
from pathlib import Path
import unittest

REPO = Path(__file__).resolve().parents[2]
CODE = REPO / "code"
UI = REPO / "ui"

FORBIDDEN_IN_STORE = frozenset({
    "kernel", "hybrid", "ui", "quota_brakes",
    "modes", "modes.tight", "seminar", "shared.seminar",
    "model_runner", "agent_runner", "private_review",
    "shared.model_runner", "shared.agent_runner", "shared.private_review",
    "decomposition_prover", "strategies", "branches", "investigations",
    "loose_prover", "loose_research", "hybrid_chair", "pipeline_advice",
})

FORBIDDEN_IN_KERNEL = frozenset({
    "hybrid", "ui", "quota_brakes",
    "decomposition_prover", "strategies", "branches", "investigations",
    "loose_prover", "loose_research", "hybrid_chair", "pipeline_advice",
})

FORBIDDEN_IN_HYBRID = frozenset({
    "ui", "quota_brakes", "awareness",
    "modes", "modes.tight", "seminar", "shared.seminar",
    "decomposition_prover", "strategies", "branches", "investigations",
    "loose_prover", "loose_research", "hybrid_chair", "pipeline_advice",
    "research_landscape", "institution",
})


def _ast_imports(path: Path) -> set[str]:
    """Return all imported module names (top-level and dotted) referenced anywhere in ``path``."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.add(alias.name)
                found.add(alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
            found.add(node.module.split(".")[0])
            for alias in node.names:
                found.add(f"{node.module}.{alias.name}")
    return found


def _assert_acyclic(pkg_dir: Path, pkg_name: str, tc: unittest.TestCase) -> None:
    files = {
        f"{pkg_name}.{p.relative_to(pkg_dir).with_suffix('').as_posix().replace('/', '.')}": p
        for p in pkg_dir.rglob("*.py")
        if p.name != "__init__.py"
    }
    graph: dict[str, set[str]] = {}
    for mod, path in files.items():
        imports = _ast_imports(path)
        deps = {m for m in files if m != mod and m in imports}
        graph[mod] = deps
    try:
        list(TopologicalSorter(graph).static_order())
    except CycleError as exc:
        tc.fail(f"Circular import cycle detected inside {pkg_name}/: {exc.args[1]}")


class ArchitectureDAGTests(unittest.TestCase):
    def test_store_layer_is_acyclic_and_pure(self):
        store_dir = CODE / "store"
        _assert_acyclic(store_dir, "store", self)
        for path in sorted(store_dir.rglob("*.py")):
            imports = _ast_imports(path)
            bad = sorted(imports & FORBIDDEN_IN_STORE)
            self.assertEqual(bad, [], f"{path.relative_to(REPO)} must not import {bad}")

    def test_kernel_layer_is_acyclic_and_isolated(self):
        kernel_dir = CODE / "kernel"
        _assert_acyclic(kernel_dir, "kernel", self)
        for path in sorted(kernel_dir.rglob("*.py")):
            imports = _ast_imports(path)
            bad = sorted(imports & FORBIDDEN_IN_KERNEL)
            self.assertEqual(bad, [], f"{path.relative_to(REPO)} must not import {bad}")

    def test_hybrid_package_is_strict_dag_without_tight_or_loose_imports(self):
        hybrid_dir = CODE / "hybrid"
        _assert_acyclic(hybrid_dir, "hybrid", self)
        for path in sorted(hybrid_dir.rglob("*.py")):
            imports = _ast_imports(path)
            bad = sorted(imports & FORBIDDEN_IN_HYBRID)
            self.assertEqual(bad, [], f"{path.relative_to(REPO)} must not import {bad}")

    def test_code_never_imports_ui_or_streamlit(self):
        for path in sorted(CODE.rglob("*.py")):
            if "tests" in path.parts or path.name.startswith("test_") or "__pycache__" in path.parts:
                continue
            imports = _ast_imports(path)
            bad = sorted(imports & {"ui", "quota_brakes", "streamlit"})
            self.assertEqual(bad, [], f"{path.relative_to(REPO)} must not import UI layer: {bad}")

    def test_dead_streamlit_and_awareness_modules_stay_deleted(self):
        retired = [
            REPO / ".streamlit",
            CODE / "awareness.py",
            UI / "app.py",
            UI / "config_panel.py",
            UI / "events.py",
            UI / "board_panel.py",
            UI / "ledger_panel.py",
            UI / "widgets.py",
            UI / "progress_monitor.py",
            UI / "theme.py",
        ]
        for p in retired:
            self.assertFalse(p.exists(), f"Retired dead module should not exist: {p.relative_to(REPO)}")
        for path in sorted(UI.glob("*.py")) + sorted((UI / "routes").glob("*.py")):
            if path.name.startswith("test_"):
                continue
            self.assertNotIn("streamlit", _ast_imports(path), f"{path.relative_to(REPO)} still imports streamlit")

    def test_prompts_use_five_clean_folders(self):
        prompts_dir = REPO / "prompts"
        subdirs = sorted(p.name for p in prompts_dir.iterdir() if p.is_dir())
        self.assertEqual(subdirs, ["hybrid", "loose", "roles", "shared", "tight"])

    def test_hybrid_uses_canonical_package_imports_only(self):
        shims = {
            "hybrid_store", "question_queue", "hybrid_dispatch", "hybrid_evidence",
            "hybrid_commands", "hybrid_engine", "hybrid_actions", "qed_mailbox",
            "research_network", "watcher_effort", "initiative", "method_watch",
            "network_events", "network_mail",
        }
        for path in sorted((CODE / "hybrid").glob("*.py")):
            bad = sorted(_ast_imports(path) & shims)
            self.assertEqual(bad, [], f"{path.relative_to(REPO)} should import store.*/hybrid.* directly, not {bad}")

    def test_code_root_has_only_cli_entrypoints(self):
        root_files = sorted(p.name for p in CODE.glob("*.py"))
        self.assertEqual(
            root_files,
            ["launch_guard.py", "pipeline.py", "smoke_test.py"],
            f"Only CLI entrypoints belong at code/ root; found: {root_files}",
        )


class LaunchFiles(unittest.TestCase):
    def test_every_prompt_the_launch_check_needs_exists(self):
        import re
        from pathlib import Path
        root = Path(__file__).resolve().parents[2]
        named = set(re.findall(r'"([a-z_]+/[a-z_/]+\.md)"', (root / "code/smoke_test.py").read_text(encoding="utf8")))
        self.assertGreater(len(named), 15)
        self.assertEqual([n for n in sorted(named) if not (root / "prompts" / n).is_file()], [])


if __name__ == "__main__":
    unittest.main()
