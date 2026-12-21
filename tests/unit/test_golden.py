"""Golden test: one small unit of each of Cases 01 to 03 against fixtures in tests/golden/.

The fixtures were written once on Windows by scripts/make_golden_fixtures.py, which also defines
the units, so generator and test share one definition. The units run on Windows only, on Adi's
machine and in the Windows CI job, and are compared exactly; other systems skip them. No sweep runs
here.
"""

from __future__ import annotations

import importlib.util
import io
import os
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    "make_golden_fixtures", ROOT / "scripts" / "make_golden_fixtures.py"
)
assert _spec is not None and _spec.loader is not None
gold = importlib.util.module_from_spec(_spec)
sys.modules["make_golden_fixtures"] = gold
_spec.loader.exec_module(gold)

GOLDEN = Path(os.environ.get("ABF_GOLDEN_DIR", ROOT / "tests" / "golden"))
WINDOWS = sys.platform == "win32"
windows_only = pytest.mark.skipif(not WINDOWS, reason="the golden units run on Windows only")


def read(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, float_precision="round_trip")


def assert_exact(frame: pd.DataFrame, name: str) -> None:
    path = GOLDEN / name
    stored = path.read_bytes()
    fresh = gold.csv_text(frame).encode("utf-8")
    where = ""
    if fresh != stored:
        old = read(path)
        new = pd.read_csv(io.StringIO(fresh.decode("utf-8")), float_precision="round_trip")
        mask = (old != new) & ~(old.isna() & new.isna()) if old.shape == new.shape else None
        where = (
            f"shape {old.shape} against {new.shape}"
            if mask is None
            else str(new[mask.any(axis=1)].head(3).to_dict("records"))
        )
    assert fresh == stored, f"{name} differs from the fixture: {where}"


@windows_only
def test_golden_case01():
    assert_exact(gold.case01_unit(ROOT), gold.FIXTURES["case01"])


@windows_only
def test_golden_case02():
    assert_exact(gold.case02_unit(ROOT), gold.FIXTURES["case02"])


@windows_only
def test_golden_case03_simulated():
    assert_exact(gold.case03_unit(ROOT, "simulated"), gold.FIXTURES["case03_simulated"])


@windows_only
def test_golden_case03_opsd():
    name = gold.FIXTURES["case03_opsd"]
    if not (ROOT / gold.OPSD_SLICE).exists():
        pytest.skip("the 2019 load slice is absent")
    if not (GOLDEN / name).exists():
        pytest.skip("the 2019 slice fixture was not generated")
    assert_exact(gold.case03_unit(ROOT, "opsd"), name)
