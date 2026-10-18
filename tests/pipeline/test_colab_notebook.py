"""
Namma Space: Colab Smoke Test Notebook Audit Tests (Phase 3)
Tests:
- Loads notebooks/smoke_test_colab.ipynb JSON structure
- Compiles every code cell with compile() to ensure syntax correctness
- Verifies that no cell contains a '!' shell command
- Verifies that no cell contains a bare [U] outside a comment
- Performs AST analysis to ensure all referenced modules are properly imported
"""

import ast
import json
from pathlib import Path
import pytest

NOTEBOOK_PATH = Path(__file__).resolve().parent.parent.parent / "notebooks" / "smoke_test_colab.ipynb"


class TestColabSmokeNotebook:
    def test_notebook_exists_and_loads_valid_json(self):
        assert NOTEBOOK_PATH.is_file(), f"Notebook not found at: {NOTEBOOK_PATH}"
        data = json.loads(NOTEBOOK_PATH.read_text(encoding="utf-8"))
        assert "cells" in data
        assert len(data["cells"]) >= 5

    def test_no_shell_exclamation_commands(self):
        """Asserts that no code cell contains a '!' shell command."""
        data = json.loads(NOTEBOOK_PATH.read_text(encoding="utf-8"))
        for cell_idx, cell in enumerate(data["cells"]):
            if cell.get("cell_type") != "code":
                continue
            source_lines = cell.get("source", [])
            for line_idx, line in enumerate(source_lines):
                stripped = line.strip()
                # Check for ! shell command invocation
                assert not stripped.startswith("!"), (
                    f"Cell {cell_idx}, line {line_idx} contains a shell '!' command: '{stripped}'"
                )

    def test_no_bare_unverified_u_markers_outside_comments(self):
        """Asserts that no code cell contains a bare [U] outside a comment."""
        data = json.loads(NOTEBOOK_PATH.read_text(encoding="utf-8"))
        for cell_idx, cell in enumerate(data["cells"]):
            if cell.get("cell_type") != "code":
                continue
            source_lines = cell.get("source", [])
            for line_idx, line in enumerate(source_lines):
                if "[U]" in line:
                    # [U] must only appear in a comment (after #)
                    comment_pos = line.find("#")
                    u_pos = line.find("[U]")
                    assert comment_pos != -1 and comment_pos < u_pos, (
                        f"Cell {cell_idx}, line {line_idx} contains a bare [U] outside a comment: '{line}'"
                    )

    def test_all_code_cells_compile_cleanly(self):
        """Compiles every code cell with compile() to catch Python syntax errors."""
        data = json.loads(NOTEBOOK_PATH.read_text(encoding="utf-8"))
        code_cells = [c for c in data["cells"] if c.get("cell_type") == "code"]
        assert len(code_cells) >= 5, "Expected at least 5 code cells in notebook"

        for idx, cell in enumerate(code_cells):
            source = "".join(cell.get("source", []))
            try:
                compiled = compile(source, f"<notebook_cell_{idx}>", "exec")
                assert compiled is not None
            except SyntaxError as e:
                pytest.fail(f"Syntax error in notebook code cell {idx}: {e}")

    def test_ast_imports_and_undefined_module_check(self):
        """Checks AST across all cells to verify required modules are imported."""
        data = json.loads(NOTEBOOK_PATH.read_text(encoding="utf-8"))
        code_cells = [c for c in data["cells"] if c.get("cell_type") == "code"]

        # Collect all imported names across cells
        imported_names = set()
        for cell in code_cells:
            source = "".join(cell.get("source", []))
            tree = ast.parse(source)
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        imported_names.add(alias.asname or alias.name)
                elif isinstance(node, ast.ImportFrom):
                    for alias in node.names:
                        imported_names.add(alias.asname or alias.name)

        # Essential standard library modules used in the notebook
        essential_modules = {"os", "sys", "json", "time", "subprocess", "Path", "shutil"}
        for mod in essential_modules:
            assert mod in imported_names, f"Essential module/class '{mod}' was not imported across notebook cells"
