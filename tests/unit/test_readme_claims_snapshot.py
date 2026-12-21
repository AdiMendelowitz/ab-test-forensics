"""The committed README claims snapshots match the tracked files and react to changes."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "readme_values_snapshot.py"
spec = importlib.util.spec_from_file_location("readme_values_snapshot_t", SCRIPT)
assert spec is not None and spec.loader is not None
snap = importlib.util.module_from_spec(spec)
sys.modules["readme_values_snapshot_t"] = snap
spec.loader.exec_module(snap)


def committed(case_id: str) -> bytes:
    path = snap.SNAPSHOT_DIR / f"{case_id}.tsv"
    if not path.is_file():
        pytest.skip(f"{case_id}.tsv not written yet")
    return path.read_bytes()


def first_row(case_id: str, artefact_suffix: tuple[str, ...] = ("",)) -> list[str]:
    for line in committed(case_id).decode("utf-8").splitlines()[1:]:
        cols = line.split("\t")
        if cols[6] == "matched" and cols[4].endswith(artefact_suffix):
            return cols
    raise AssertionError("no matched row")


@pytest.mark.parametrize("case_id", sorted(snap.CASES))
def test_snapshot_files_have_the_header_and_lf(case_id: str) -> None:
    data = committed(case_id)
    header = "\t".join(snap.check.CLAIMS_HEADER).encode("utf-8")
    assert data.split(b"\n", 1)[0] == header
    assert b"\r" not in data
    assert data.endswith(b"\n")


@pytest.mark.slow
@pytest.mark.parametrize("case_id", sorted(snap.CASES))
def test_snapshot_matches_the_tracked_files(case_id: str, tmp_path: Path) -> None:
    expected = committed(case_id)  # skips before the tree is built when the file is not written
    snap.tracked_tree(ROOT, tmp_path / "tree")
    assert snap.snapshot_text(tmp_path / "tree", case_id).encode("utf-8") == expected


@pytest.mark.slow
def test_a_changed_digit_changes_the_snapshot(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    snap.tracked_tree(ROOT, tree)
    row = first_row("case02")
    token, line_no = row[1], int(row[2])
    readme = tree / "case_studies" / snap.CASES["case02"] / "README.md"
    lines = readme.read_text(encoding="utf-8").split("\n")
    line = lines[line_no - 1]
    at = line.index(token)
    assert token in line
    end = at + len(token) - 1
    assert line[end].isdigit()
    lines[line_no - 1] = line[:end] + str((int(line[end]) + 1) % 10) + line[end + 1 :]
    readme.write_text("\n".join(lines), encoding="utf-8", newline="")
    assert snap.snapshot_text(tree, "case02").encode("utf-8") != committed("case02")


@pytest.mark.slow
def test_a_removed_artefact_changes_the_snapshot(tmp_path: Path) -> None:
    tree = tmp_path / "tree"
    snap.tracked_tree(ROOT, tree)
    row = first_row("case02", (".csv", ".json"))
    (tree / row[4]).unlink()
    assert snap.snapshot_text(tree, "case02").encode("utf-8") != committed("case02")
