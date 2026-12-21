"""Tests for the --claims-map mode of readme_values_check.py (synthetic fixtures only)."""

from __future__ import annotations

import csv
import importlib.util
import io
import json
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "readme_values_check.py"
spec = importlib.util.spec_from_file_location("readme_values_check_cm", SCRIPT)
assert spec is not None and spec.loader is not None
check = importlib.util.module_from_spec(spec)
sys.modules["readme_values_check_cm"] = check
spec.loader.exec_module(check)

CASE = "case_studies/01_demo"
HEADER = "# Case 01: Demo\n\n## Results\n\n"


class Repo:
    """A throwaway repository holding one case. Results and notebook are optional."""

    def __init__(self, root: Path, results: bool = True, notebook: bool = True) -> None:
        self.root = root
        (root / CASE).mkdir(parents=True)
        (root / "scripts" / "readme_values_allow").mkdir(parents=True)
        if results:
            (root / "results" / "case01").mkdir(parents=True)
        if notebook:
            output = {"output_type": "stream", "name": "stdout", "text": ["no figures here\n"]}
            cell = {"cell_type": "code", "source": [], "metadata": {}, "outputs": [output]}
            nb = {"cells": [cell], "metadata": {}, "nbformat": 4, "nbformat_minor": 5}
            (root / CASE / "analysis.ipynb").write_text(json.dumps(nb), encoding="utf-8")

    def readme(self, body: str) -> None:
        (self.root / CASE / "README.md").write_text(HEADER + body, encoding="utf-8")

    def csv(self, name: str, text: str) -> None:
        (self.root / "results" / "case01" / name).write_text(text, encoding="utf-8")

    def json(self, name: str, data: object) -> None:
        (self.root / "results" / "case01" / name).write_text(json.dumps(data), encoding="utf-8")

    def allow(self, text: str) -> None:
        (self.root / "scripts" / "readme_values_allow" / "case01.txt").write_text(
            text, encoding="utf-8"
        )

    def claims(self, capsys: pytest.CaptureFixture[str]) -> tuple[int, list[dict[str, str]]]:
        capsys.readouterr()
        code = check.main(["--root", str(self.root), "--claims-map"])
        out = capsys.readouterr().out
        return code, list(csv.DictReader(io.StringIO(out), delimiter="\t"))


def by_token(rows: list[dict[str, str]], token: str) -> dict[str, str]:
    (row,) = [r for r in rows if r["token"] == token]
    return row


def test_token_resolves_to_a_csv_cell(tmp_path: Path, capsys) -> None:
    repo = Repo(tmp_path)
    repo.readme("The treatment arm converts at 3.2409 clicks per user.\n")
    repo.csv("arms.csv", "arm,clicks_per_user\ntreatment,3.24093817\ncontrol,3.18061922\n")
    code, rows = repo.claims(capsys)
    row = by_token(rows, "3.2409")
    assert code == 0
    assert row["source_kind"] == "csv-cell"
    assert row["artefact"] == "results/case01/arms.csv"
    assert row["locator"] == "row 2 column clicks_per_user"
    assert row["status"] == "matched"
    assert row["readme_line"] == "5"


def test_token_resolves_to_a_json_key(tmp_path: Path, capsys) -> None:
    repo = Repo(tmp_path)
    repo.readme("The interim look reads 1,234,567 eligible products.\n")
    repo.json("counts.json", {"design": {"eligible_products": 1234567}})
    code, rows = repo.claims(capsys)
    row = by_token(rows, "1,234,567")
    assert code == 0
    assert row["source_kind"] == "json-key"
    assert row["artefact"] == "results/case01/counts.json"
    assert row["locator"] == "key design.eligible_products"
    assert row["status"] == "matched"


def test_allow_listed_token_points_at_its_allow_list_line(tmp_path: Path, capsys) -> None:
    repo = Repo(tmp_path)
    repo.readme("The design splits traffic 50 per cent to each arm.\n")
    repo.csv("arms.csv", "arm,clicks_per_user\ntreatment,3.24093817\n")
    repo.allow("# header comment\n50  # allocation split, from the design document\n")
    code, rows = repo.claims(capsys)
    row = by_token(rows, "50")
    assert code == 0
    assert row["source_kind"] == "allow-list"
    assert row["artefact"] == "scripts/readme_values_allow/case01.txt"
    assert row["locator"] == "line 2"
    assert row["status"] == "allowed"
    assert row["source_shown"] == "allocation split, from the design document"


def test_unmatched_token_has_no_artefact_when_the_artefacts_exist(tmp_path: Path, capsys) -> None:
    repo = Repo(tmp_path)
    repo.readme("The treatment arm converts at 3.2410 clicks per user.\n")
    repo.csv("arms.csv", "arm,clicks_per_user\ntreatment,3.24093817\n")
    code, rows = repo.claims(capsys)
    row = by_token(rows, "3.2410")
    assert code == 1
    assert row["source_kind"] == "unmatched"
    assert row["artefact"] == ""
    assert row["status"] == "unmatched"


def test_missing_artefact_is_reported_and_never_a_match(tmp_path: Path, capsys) -> None:
    repo = Repo(tmp_path, results=False, notebook=False)
    repo.readme("The treatment arm converts at 3.2409 clicks per user.\n")
    code, rows = repo.claims(capsys)
    row = by_token(rows, "3.2409")
    assert code == 1
    assert row["status"] == "artefact missing"
    assert row["source_kind"] == "unmatched"
    assert row["artefact"] == "results/case01;case_studies/01_demo/analysis.ipynb"
    assert all(r["status"] != "matched" for r in rows)


def test_match_whose_file_has_vanished_is_not_a_match(tmp_path: Path, capsys, monkeypatch) -> None:
    repo = Repo(tmp_path)
    repo.readme("The treatment arm converts at 3.2409 clicks per user.\n")
    repo.csv("arms.csv", "arm,clicks_per_user\ntreatment,3.24093817\n")
    real = check.collect_sources

    def collect_then_delete(root, case_dir, case_id):
        sources = real(root, case_dir, case_id)
        (root / "results" / "case01" / "arms.csv").unlink()
        return sources

    monkeypatch.setattr(check, "collect_sources", collect_then_delete)
    _, rows = repo.claims(capsys)
    assert by_token(rows, "3.2409")["status"] == "artefact missing"


def test_out_option_writes_the_tsv_and_keeps_stdout_free_of_it(tmp_path: Path, capsys) -> None:
    repo = Repo(tmp_path)
    repo.readme("The treatment arm converts at 3.2409 clicks per user.\n")
    repo.csv("arms.csv", "arm,clicks_per_user\ntreatment,3.24093817\n")
    target = tmp_path / "claims.tsv"
    capsys.readouterr()
    code = check.main(["--root", str(tmp_path), "--claims-map", "--out", str(target)])
    captured = capsys.readouterr()
    lines = target.read_text(encoding="utf-8").splitlines()
    assert code == 0
    assert lines[0].split("\t") == list(check.CLAIMS_HEADER)
    assert len(lines) == 2
    assert captured.out == ""
    assert "readme values check: 1 matched" in captured.err


def test_default_mode_output_is_unchanged_without_the_flag(tmp_path: Path, capsys) -> None:
    repo = Repo(tmp_path)
    repo.readme("The treatment arm converts at 3.2409 clicks per user.\n")
    repo.csv("arms.csv", "arm,clicks_per_user\ntreatment,3.24093817\n")
    capsys.readouterr()
    code = check.main(["--root", str(tmp_path)])
    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == "readme values check: 1 matched, 0 allowed, 0 unmatched in case01\n"
    with pytest.raises(SystemExit) as stop:
        check.main(["--root", str(tmp_path), "--out", str(tmp_path / "x.tsv")])
    assert stop.value.code == 2


# ----- The decision memo, checked against the same artefacts -----


def memo(repo: Repo, body: str) -> None:
    (repo.root / CASE / "decision_memo.md").write_text(HEADER + body, encoding="utf-8")


def memo_claims(repo: Repo, capsys: pytest.CaptureFixture[str]) -> tuple[int, list[dict[str, str]]]:
    capsys.readouterr()
    code = check.main(["--root", str(repo.root), "--claims-map", "--doc", "decision_memo.md"])
    out = capsys.readouterr().out
    return code, list(csv.DictReader(io.StringIO(out), delimiter="\t"))


def test_memo_token_resolves_to_the_artefact_the_readme_uses(tmp_path: Path, capsys) -> None:
    repo = Repo(tmp_path)
    repo.readme("The treatment arm converts at 3.2409 clicks per user.\n")
    memo(repo, "The treatment arm converts at 3.2409 clicks per user.\n")
    repo.csv("arms.csv", "arm,clicks_per_user\ntreatment,3.24093817\ncontrol,3.18061922\n")
    readme_code, readme_rows = repo.claims(capsys)
    memo_code, memo_rows = memo_claims(repo, capsys)
    in_readme = by_token(readme_rows, "3.2409")
    in_memo = by_token(memo_rows, "3.2409")
    assert (readme_code, memo_code) == (0, 0)
    assert in_memo["status"] == "matched"
    assert in_memo["artefact"] == in_readme["artefact"]
    assert in_memo["locator"] == in_readme["locator"]
    assert in_memo["readme_line"] == "5"


def test_memo_number_that_drifted_from_the_artefact_fails(tmp_path: Path, capsys) -> None:
    repo = Repo(tmp_path)
    repo.readme("The treatment arm converts at 3.2409 clicks per user.\n")
    memo(repo, "The treatment arm converts at 3.2410 clicks per user.\n")
    repo.csv("arms.csv", "arm,clicks_per_user\ntreatment,3.24093817\n")
    code, rows = memo_claims(repo, capsys)
    assert code == 1
    assert by_token(rows, "3.2410")["status"] == "unmatched"


def test_memo_uses_its_own_allow_list(tmp_path: Path, capsys) -> None:
    repo = Repo(tmp_path)
    repo.readme("The treatment arm converts at 3.2409 clicks per user.\n")
    memo(repo, "The design splits traffic 50 per cent to each arm.\n")
    repo.csv("arms.csv", "arm,clicks_per_user\ntreatment,3.24093817\n")
    repo.allow("50  # allocation split, from the design document\n")
    code, rows = memo_claims(repo, capsys)
    assert code == 1
    assert by_token(rows, "50")["status"] == "unmatched"
    memo_allow = tmp_path / "scripts" / "readme_values_allow" / "case01.memo.txt"
    memo_allow.write_text("50  # allocation split, from the design document\n", encoding="utf-8")
    code, rows = memo_claims(repo, capsys)
    row = by_token(rows, "50")
    assert code == 0
    assert row["status"] == "allowed"
    assert row["artefact"] == "scripts/readme_values_allow/case01.memo.txt"


def test_memo_summary_line_names_the_memo(tmp_path: Path, capsys) -> None:
    repo = Repo(tmp_path)
    repo.readme("No figures in this line.\n")
    memo(repo, "The treatment arm converts at 3.2409 clicks per user.\n")
    repo.csv("arms.csv", "arm,clicks_per_user\ntreatment,3.24093817\n")
    capsys.readouterr()
    code = check.main(["--root", str(tmp_path), "--doc", "decision_memo.md"])
    out = capsys.readouterr().out
    expected = (
        "readme values check: 1 matched, 0 allowed, 0 unmatched in case01 (decision_memo.md)\n"  # noqa: E501
    )
    assert code == 0
    assert out == expected


def test_standard_error_context_alone_gives_no_divide_by_100_hint():
    def hint(masked: str) -> bool:
        match = check.NUMBER_RE.search(masked)
        assert match is not None
        return check.own_hint(masked, match)

    assert not hint("the standard error is 0.4 here")
    assert not hint("an estimate of 2.0 (SE 0.4)")
    assert hint("a gap of 0.4 points here")
    assert hint("a rate of 0.4% here")
