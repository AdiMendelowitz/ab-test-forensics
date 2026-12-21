"""Claims snapshot for the case READMEs: one row per README number with its artefact and cell.

The committed files in scripts/readme_values_claims/ are regenerated from tracked files only, so
they are the same on every machine. A changed README number or artefact value needs `--write`
and a reviewed diff of the snapshot.
"""

from __future__ import annotations

import argparse
import contextlib
import difflib
import importlib.util
import io
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CASES = {
    "case01": "01_lost_logs_found_lift",
    "case02": "02_metric_that_told_two_stories",
    "case03": "03_when_time_becomes_the_unit",
}
REPO = Path(__file__).resolve().parents[1]
SNAPSHOT_DIR = REPO / "scripts" / "readme_values_claims"

_spec = importlib.util.spec_from_file_location(
    "readme_values_check_snap", Path(__file__).resolve().with_name("readme_values_check.py")
)
assert _spec is not None and _spec.loader is not None
check = importlib.util.module_from_spec(_spec)
sys.modules["readme_values_check_snap"] = check
_spec.loader.exec_module(check)


def _wanted(rel: str) -> bool:
    parts = rel.split("/")
    folders = set(CASES.values())
    if len(parts) == 3 and parts[0] == "case_studies" and parts[1] in folders:
        return parts[2] in ("README.md", "analysis.ipynb")
    if len(parts) >= 3 and parts[0] == "results" and parts[1] in CASES:
        return rel.endswith((".csv", ".json"))
    if parts[:2] == ["scripts", "readme_values_allow"]:
        return len(parts) == 3 and rel.endswith(".txt")
    return False


def tracked_tree(repo: Path, dest: Path) -> None:
    """Copy the tracked README, notebook, result and allow-list files of CASES into dest."""
    if dest.exists() and any(dest.iterdir()):
        raise FileExistsError(f"{dest} is not empty")
    out = subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "ls-files",
            "-z",
            "--",
            "case_studies",
            "results",
            "scripts/readme_values_allow",
        ],
        check=True,
        capture_output=True,
    ).stdout.decode("utf-8")
    for rel in filter(None, out.split("\0")):
        if _wanted(rel):
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(repo / rel, target)
    dest.mkdir(parents=True, exist_ok=True)


def snapshot_text(tree: Path, case_id: str) -> str:
    """The claims map of one case as LF text."""
    tree = tree.resolve()
    case_dir = tree / "case_studies" / CASES[case_id]
    with contextlib.redirect_stdout(io.StringIO()):
        result = check.check_case(tree, case_dir, tree / "scripts" / "readme_values_allow")
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        check.write_claims_map(tree, [result], None)
    return buffer.getvalue()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="compare with the committed files")
    mode.add_argument("--write", action="store_true", help="rewrite the committed files")
    parser.add_argument("--case", action="append", choices=sorted(CASES))
    parser.add_argument("--work", type=Path, help="scratch folder (default: a temporary one)")
    args = parser.parse_args(argv)
    cases = args.case or list(CASES)
    with contextlib.ExitStack() as stack:
        work = args.work or Path(stack.enter_context(tempfile.TemporaryDirectory()))
        tree = (work / "tree").resolve()
        tracked_tree(REPO, tree)
        failed = False
        for case_id in cases:
            if not (tree / "case_studies" / CASES[case_id] / "README.md").is_file():
                print(f"SNAPSHOT SKIP {case_id} (no README)")
                continue
            text = snapshot_text(tree, case_id)
            path = SNAPSHOT_DIR / f"{case_id}.tsv"
            rows = text.splitlines()[1:]
            if args.write:
                SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
                path.write_bytes(text.encode("utf-8"))
                matched = sum(1 for r in rows if r.split("\t")[6] == "matched")
                print(
                    f"SNAPSHOT WRITTEN {case_id} rows={len(rows)} matched={matched} "
                    f"unmatched={len(rows) - matched}"
                )
                continue
            committed = path.read_bytes().decode("utf-8") if path.is_file() else None
            if committed == text:
                print(f"SNAPSHOT OK {case_id} rows={len(rows)}")
                continue
            failed = True
            print(
                f"SNAPSHOT DIFF {case_id}"
                + (" (snapshot file missing)" if committed is None else "")
            )
            diff = difflib.unified_diff(
                (committed or "").splitlines(), text.splitlines(), lineterm=""
            )
            print("\n".join(list(diff)[:40]))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
