"""Case 03 notebook: the language rules of the specification, clean outputs."""

from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

REPO = Path(__file__).resolve().parents[2]
NB = REPO / "case_studies" / "03_when_time_becomes_the_unit" / "analysis.ipynb"
BANNED = re.compile(r"\b(correct|incorrect|right|wrong|passes|passed|fails|failed)\b", re.I)
DASHES = ("\u2013", "\u2014")


def _cells() -> list[dict]:
    return json.loads(NB.read_text(encoding="utf-8"))["cells"]


def _text() -> str:
    return "\n".join("".join(cell["source"]) for cell in _cells())


def test_no_cell_uses_a_banned_verdict_word() -> None:
    hits = [m.group(0) for m in BANNED.finditer(_text())]
    assert hits == []


def test_no_sentence_describes_the_simulated_incentive_as_real() -> None:
    sentences = re.split(r"(?<=[.!?])\s+|\n", _text())
    hits = [s for s in sentences if re.search(r"\bincentive\b", s, re.I)
            and re.search(r"\breal\b", s, re.I)
            and "simulated" not in s and "not real" not in s]  # fmt: skip
    assert hits == []


def test_diagnostics_say_flagged_or_did_not_flag() -> None:
    text = _text()
    assert '"flagged" or "did not flag"' in text
    assert 'verdict = "flagged" if flagged else "did not flag"' in text


def test_the_notebook_text_has_no_dash_characters_and_no_carriage_return() -> None:
    assert not any(d in _text() for d in DASHES)
    assert b"\r" not in NB.read_bytes()


def test_the_executed_notebook_has_output_and_no_error_output() -> None:
    code = [c for c in _cells() if c["cell_type"] == "code"]
    printing = [c for c in code if "print(" in "".join(c["source"])]
    assert printing
    for cell in printing:
        kinds = [o.get("output_type") for o in cell.get("outputs", [])]
        assert "stream" in kinds, f"cell {cell['id']} carries no stream output"
        assert "error" not in kinds, f"cell {cell['id']} carries an error output"


PREFIXES = (
    "ABF_VALUE E-A ",
    "ABF_VALUE E-B ",
    "ABF_VALUE treated_share ",
    "ABF_VALUE exit_profile ",
    "ABF_VALUE exit_profile_differs ",
    "ABF_VALUE residual_sd ",
    "ABF_VALUE provenance ",
)


def _abf_lines() -> list[str]:
    lines = []
    for cell in _cells():
        for out in cell.get("outputs", []):
            if out.get("output_type") == "stream":
                lines += "".join(out["text"]).splitlines()
    return [line for line in lines if line.startswith("ABF_VALUE ")]


def test_every_abf_value_prefix_occurs_at_the_start_of_an_output_line() -> None:
    lines = _abf_lines()
    for prefix in PREFIXES:
        assert any(line.startswith(prefix) for line in lines), prefix


def test_the_profile_verdict_names_its_multiplicity_method() -> None:
    (line,) = [x for x in _abf_lines() if x.startswith("ABF_VALUE exit_profile_differs ")]
    assert "method=bonferroni" in line and "critical_value=" in line


def test_printed_estimates_equal_the_run_cell_table() -> None:
    table = REPO / "results" / "case03" / "run_cell.csv"
    if not table.exists():
        pytest.skip("results/case03/run_cell.csv is not committed; compared where it exists")
    draw = pd.read_csv(table)
    compared = 0
    for line in _abf_lines():
        if not line.startswith(("ABF_VALUE E-A ", "ABF_VALUE E-B ")):
            continue
        _, estimator, method, outcome, w, *rest = line.split()
        fields = dict(tok.split("=", 1) for tok in rest)
        rows = draw[
            draw["outcome"].eq(outcome) & draw["estimator"].eq(estimator)
            & draw["method"].eq(method) & draw["w"].eq(int(w.removeprefix("w=")))
        ]  # fmt: skip
        assert outcome == "adjusted" and len(rows) == 1, line
        for name in ("estimate", "lower", "upper"):
            decimals = max(0, -Decimal(fields[name]).as_tuple().exponent)
            assert abs(float(fields[name]) - float(rows[name].iloc[0])) <= 0.5 * 10**-decimals
            compared += 1
    assert compared >= 9


def test_every_figure_cell_wrote_a_figure_file() -> None:
    folder = NB.parent / "figures"
    # README media (dark variants, GIF stills) share this folder; count the notebook's own.
    own = (p for p in folder.glob("fig*.png") if not p.stem.endswith(("-dark", "_still")))
    names = sorted(p.name for p in own)
    assert len(names) == 5 and all((folder / n).stat().st_size > 0 for n in names)
