"""Case 03 notebook builder: it reproduces the committed notebook and keeps the notebook's rules."""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

import nbformat
import pytest

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "scripts" / "build_case03_notebook.py"
NB = REPO / "case_studies" / "03_when_time_becomes_the_unit" / "analysis.ipynb"
FILES = (
    SCRIPT,
    REPO / "tests" / "unit" / "test_build_case03_notebook.py",
    REPO / "tests" / "unit" / "test_case03_notebook.py",
)
FIGURES = (
    "fig1_one_week_load_assignment.png",
    "fig2_one_estimate_five_intervals.png",
    "fig3_exit_switch_on_profiles.png",
    "fig4_aa_rejection_by_L.png",
    "fig5_eb_bias_by_washout.png",
)
PROFILE_COMMENT = "# descriptive profile, not a validated estimator"


@pytest.fixture(scope="module")
def committed() -> nbformat.NotebookNode:
    return nbformat.read(NB, as_version=4)


def _code(nb) -> list:
    return [c for c in nb.cells if c.cell_type == "code"]


def test_builder_matches_committed_notebook(tmp_path) -> None:
    output = tmp_path / "analysis.ipynb"
    subprocess.run([sys.executable, str(SCRIPT), "--out", str(output)], check=True)
    actual = nbformat.read(output, as_version=4)
    committed = nbformat.read(NB, as_version=4)
    assert len(actual.cells) == len(committed.cells)
    for actual_cell, committed_cell in zip(actual.cells, committed.cells, strict=True):
        assert actual_cell.cell_type == committed_cell.cell_type
        assert actual_cell.source == committed_cell.source
        assert actual_cell.id == committed_cell.id


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.name)
def test_no_line_is_longer_than_100_characters(path: Path) -> None:
    long = [i for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if len(line) > 100]  # fmt: skip
    assert long == []


def test_cell_ids_are_unique_and_valid(committed) -> None:
    ids = [c.id for c in committed.cells]
    assert len(ids) == len(set(ids))
    assert all(re.match(r"[A-Za-z0-9_-]{1,64}$", i) for i in ids)


def test_sections_follow_the_eight_steps_in_order(committed) -> None:
    headings = []
    for cell in committed.cells:
        if cell.cell_type == "markdown":
            headings += re.findall(r"^## (.+)$", cell.source, flags=re.MULTILINE)
    numbered = [int(m.group(1)) for h in headings if (m := re.match(r"(\d+)\. ", h))]
    assert numbered == [1, 2, 3, 4, 5, 6, 7, 8]
    assert headings[-1] == "Two-minute version"


def test_no_function_or_class_is_defined_in_any_code_cell(committed) -> None:
    kinds = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)
    hits = [c.id for c in _code(committed) if any(isinstance(n, kinds)
            for n in ast.walk(ast.parse(c.source)))]  # fmt: skip
    assert hits == []


def test_profile_cell_is_one_tagged_cell_with_its_first_line_comment(committed) -> None:
    tagged = [c for c in _code(committed) if "profile" in c.metadata.get("tags", [])]
    assert len(tagged) == 1
    cell = tagged[0]
    assert cell.source.splitlines()[0] == PROFILE_COMMENT
    assert "tb.Z95" in cell.source and "1.959964" not in cell.source
    assert "import " not in cell.source


def test_builder_has_no_literal_z_value_and_no_hard_coded_replicate_count() -> None:
    text = SCRIPT.read_text(encoding="utf-8")
    for banned in ("1.959964", "== 2000", "eq(2000)"):
        assert banned not in text, banned


def test_text_beside_the_profile_cell_makes_no_coverage_claim(committed) -> None:
    index = next(i for i, c in enumerate(committed.cells) if c.metadata.get("tags") == ["profile"])
    text = committed.cells[index - 1].source + committed.cells[index].source
    assert re.search(r"\b(covers?|coverage|calibrat\w*)\b", text, re.IGNORECASE) is None


def test_every_figure_is_saved_by_name_at_dpi_120(committed) -> None:
    source = "\n".join(c.source for c in _code(committed))
    for name in FIGURES:
        assert f'FIG / "{name}", dpi=120' in source
    assert source.count("dpi=120") == len(FIGURES)


def test_notebook_reads_the_committed_tables_and_uses_the_shared_style(committed) -> None:
    source = "\n".join(c.source for c in _code(committed))
    assert "from abforensics.reporting import PALETTE, apply_style" in source
    for name in ("run_cell.csv", "oc_aa.csv", "oc_effect.csv"):
        assert name in source
    assert re.search(r"#[0-9a-fA-F]{6}\b", source) is None
