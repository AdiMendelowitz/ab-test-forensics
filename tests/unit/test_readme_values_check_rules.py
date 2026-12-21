"""Rules of readme_values_check.py added in R19: HTML attributes, percent columns, candidate cost.

Synthetic fixtures only. Each test fails on the checker as it stood before those rules.
"""

from __future__ import annotations

import importlib.util
import random
import sys
from decimal import Decimal
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "readme_values_check.py"
spec = importlib.util.spec_from_file_location("readme_values_check_rules", SCRIPT)
assert spec is not None and spec.loader is not None
check = importlib.util.module_from_spec(spec)
sys.modules["readme_values_check_rules"] = check
spec.loader.exec_module(check)

HELD_BOUND = 1  # candidate entries one token holds for 5,000 equivalent single-token records


def tokens_of(tmp_path: Path, body: str) -> list:
    path = tmp_path / "README.md"
    path.write_text("# Case\n\n## Results\n\n" + body, encoding="utf-8")
    return check.readme_tokens(path, "README.md")


def source(value: str, i: int, col: str = "rate", words: frozenset[str] = frozenset()):
    return check.Source(
        Decimal(value), None, None, "results/case99/x.csv", f"row {i} column {col}",
        f"results/case99/x.csv#r{i}", value, col, words, f"x|{col}",
    )  # fmt: skip


def test_html_attribute_values_are_not_claims_but_alt_text_is(tmp_path: Path) -> None:
    line = '<img src="fig.png" width="720" alt="Coverage reached 52.9% of runs">\n'
    assert [t.text for t in tokens_of(tmp_path, line)] == ["52.9%"]


def test_a_tag_that_spans_lines_is_masked_on_each_line(tmp_path: Path) -> None:
    body = '<img src="fig.png"\n     width="720" height=300\n     alt="up 8.5% on 12 days"\n/>\n'
    assert [t.text for t in tokens_of(tmp_path, body)] == ["8.5%", "12"]


def test_numbers_outside_tags_are_unchanged(tmp_path: Path) -> None:
    body = "The width was 720 and p < 0.05 with 5 > 3 here.\n"
    assert [t.text for t in tokens_of(tmp_path, body)] == ["720", "0.05", "5", "3"]


def test_percent_header_gives_hint100_to_that_column_only(tmp_path: Path) -> None:
    body = "| group | % share | level |\n|---|---|---|\n| a | 52.9 | 1.5 |\n| b | 47.1 | 2.5 |\n"
    cells = {t.text: t.hint100 for t in tokens_of(tmp_path, body)}
    assert cells == {"52.9": True, "47.1": True, "1.5": False, "2.5": False}


def test_word_percent_in_a_header_counts_and_other_tables_do_not(tmp_path: Path) -> None:
    body = "| n | percent |\n|---|---|\n| 3 | 12.5 |\n\n| n | level |\n|---|---|\n| 3 | 12.5 |\n"
    tokens = tokens_of(tmp_path, body)
    assert [(t.text, t.hint100) for t in tokens if t.text == "12.5"] == [
        ("12.5", True),
        ("12.5", False),
    ]


def test_a_number_in_a_percent_header_row_is_not_hinted(tmp_path: Path) -> None:
    body = "| n | Coverage, % (200 replicates) |\n|---|---|\n| 3 | 95.5 |\n"
    cells = {t.text: t.hint100 for t in tokens_of(tmp_path, body)}
    assert cells == {"200": False, "3": False, "95.5": True}


def grid(root: Path, rows: str) -> Path:
    results = root / "results" / "case99"
    results.mkdir(parents=True)
    (results / "x.csv").write_text(rows, encoding="utf-8")
    case = root / "case_studies" / "99_demo"
    case.mkdir(parents=True)
    return case


def run_case(root: Path, case: Path, body: str) -> dict[str, tuple[str, str]]:
    (case / "README.md").write_text("# Case\n\n## Results\n\n" + body, encoding="utf-8")
    result = check.check_case(root, case, root / "allow")
    return {t.text: (t.status, t.source) for t in result.tokens}


def test_percent_column_reads_x100_only_for_a_cell_that_matched_nothing(tmp_path: Path) -> None:
    rows = "rate,share\n0.123,0.5\n0.456,0.25\n0.789,0.75\n"
    case = grid(tmp_path, rows)
    table = (
        "| row | Share, % | Rate |\n|---|---:|---:|\n| a | 50.0 | 0.123 |\n| b | 25.0 | 0.456 |\n"
    )
    seen = run_case(tmp_path, case, table)
    assert seen["50.0"][0] == "matched" and "(x100 route)" in seen["50.0"][1]
    assert seen["0.123"][0] == "matched" and "(x100 route)" not in seen["0.123"][1]
    # a cell that matches as written under a percent header keeps that source
    plain = (
        "| row | Share, % | Rate |\n|---|---:|---:|\n| a | 0.5 | 0.123 |\n| b | 0.25 | 0.456 |\n"
    )
    kept = run_case(tmp_path, case, plain)
    assert kept["0.5"] == ("matched", "results/case99/x.csv row 2 column share = 0.5")


def test_five_thousand_equivalent_records_give_one_winner_and_a_bounded_list() -> None:
    sources = [source("0.123", i) for i in range(5000)]
    tokens = check.line_tokens("The rate was 0.123 in the run.", 1, "README.md", check.Layout())
    assert [t.text for t in tokens] == ["0.123"]
    check.resolve(tokens, check.SourceIndex(sources))
    tok = tokens[0]
    assert len(tok.cands) <= HELD_BOUND
    assert tok.status == "matched"
    assert tok.chosen is sources[0]


def test_records_that_two_tokens_share_all_stay_candidates() -> None:
    sources = [source("0.123", i, "a") for i in range(50)] + [
        source("0.456", i, "b") for i in range(50)
    ]
    tokens = check.line_tokens("Rates were 0.123 and 0.456.", 1, "README.md", check.Layout())
    check.resolve(tokens, check.SourceIndex(sources))
    assert [len(t.cands) for t in tokens] == [50, 50]


def naive_candidates(tok, index):
    """The match loop as it was before the float fast path: every window source via match_kind."""
    scales = (1, 100) if (tok.pct or tok.hint100) and not tok.sci else (1,)
    found = []
    for k in scales:
        for lo, hi in check.search_bounds(tok, k):
            for src in index.window(min(lo, hi), max(lo, hi)):
                kind = check.match_kind(tok, src, k)
                if kind:
                    found.append((src, kind, k))
    return found


def test_float_fast_path_gives_the_candidates_of_the_decimal_loop() -> None:
    rng = random.Random(20261220)
    values = [
        "0.05",
        "0.0500000001",
        "0.045",
        "0.055",
        "0.0549999999",
        "0.0450000001",
        "5",
        "-0.05",
    ]
    values += [f"{rng.uniform(-1, 1):.{rng.randint(1, 8)}f}" for _ in range(3000)]
    values += [f"{rng.randint(0, 400)}" for _ in range(500)]
    values += (
        ["0", "0.0", "-0.0", "0.00"] * 30 + ["0.05"] * 40 + ["-0.05"] * 20 + ["0.0005", "-0.0005"]
    )
    values += ["12.5", "-12.5", "0.125", "-0.125", "1.25", "100", "-100", "1", "-1"] * 3
    sources = [source(v, i) for i, v in enumerate(values)]
    sources += [
        check.Source(Decimal("0.05"), 2, 1, "nb", "cell 1", "nb#c1", "0.05", "", frozenset()),
        check.Source(Decimal("5.0"), 1, 2, "nb", "cell 2", "nb#c2", "5.0", "", frozenset()),
    ]
    index = check.SourceIndex(sources)
    texts = ["0.05", "5%", "-0.05", "0.1", "0.050", "5", "12", "0.0", "-5.0%", "3.2e-4", "0"]
    texts += ["0%", "0.00%", "100%", "-12.5", "12.5", "0.1%", "0.0005", "1", "-1", "125", "-0.0"]
    for text in texts:
        for hint in (False, True):
            for tok in check.line_tokens(f"x {text} y", 1, "R", check.Layout(points=hint)):
                got = check.candidates(tok, index)
                want = naive_candidates(tok, index)
                assert [(s.record, s.where, kind, k) for s, kind, k in got] == [
                    (s.record, s.where, kind, k) for s, kind, k in want
                ], (text, hint)
