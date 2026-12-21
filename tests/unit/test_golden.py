"""Golden test: one small unit of each of Cases 01 to 03 against fixtures in tests/golden/.

The fixtures were written once on Windows by scripts/make_golden_fixtures.py, which also defines
the units, so generator and test share one definition. On Windows every unit is compared exactly.
Elsewhere Cases 01 and 02 are compared exactly and Case 03 by column: key columns and decision
fields exactly, estimate and half-width within the relative tolerance of the committed record
comparison. No sweep runs here.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import os
import sys
from pathlib import Path

import numpy as np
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

# Copied from the tolerance file of the record comparison, which is not tracked (see the last test).
REL = 2e-09
SCALE = {
    "simulated_L6": {"estimate": 0.004621808017190736, "half_width": 0.011100880144133182},
    "opsd_2019_L6": {"estimate": 0.011749539372581167, "half_width": 0.012746536409338378},
}
DECISION = ("covers", "reject", "status", "branch", "nq_first", "nq_second")


def within(a, b, s):
    """|a - b| <= REL * max(|a|, |b|, s); NaN agrees only with NaN."""
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    na, nb = np.isnan(a), np.isnan(b)
    scale = np.fmax(np.fmax(np.abs(a), np.abs(b)), s)
    scale = np.where(np.isnan(scale), 0.0, scale)
    diff = np.where(na | nb, 0.0, np.abs(a - b))
    return (na & nb) | (~na & ~nb & (diff <= REL * scale))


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


def assert_by_column(frame: pd.DataFrame, name: str, unit: str) -> None:
    old = read(GOLDEN / name)
    new = pd.read_csv(io.StringIO(gold.csv_text(frame)), float_precision="round_trip")
    assert list(new.columns) == list(old.columns)
    assert len(new) == len(old)
    for column in ("rep", *gold.KEY_FIELDS, *DECISION):
        assert new[column].equals(old[column]), f"{name}: column {column} differs"
    for column, scale in SCALE[unit].items():
        ok = within(new[column], old[column], scale)
        assert ok.all(), (
            f"{name}: {column} outside the tolerance in rows {list(np.flatnonzero(~ok))}"
        )


def test_golden_case01():
    assert_exact(gold.case01_unit(ROOT), gold.FIXTURES["case01"])


def test_golden_case02():
    assert_exact(gold.case02_unit(ROOT), gold.FIXTURES["case02"])


def test_golden_case03_simulated():
    frame = gold.case03_unit(ROOT, "simulated")
    name = gold.FIXTURES["case03_simulated"]
    if WINDOWS:
        assert_exact(frame, name)
    else:
        assert_by_column(frame, name, "simulated_L6")


def test_golden_case03_opsd():
    name = gold.FIXTURES["case03_opsd"]
    if not (ROOT / gold.OPSD_SLICE).exists():
        pytest.skip("the 2019 load slice is absent")
    if not (GOLDEN / name).exists():
        pytest.skip("the 2019 slice fixture was not generated")
    frame = gold.case03_unit(ROOT, "opsd")
    if WINDOWS:
        assert_exact(frame, name)
    else:
        assert_by_column(frame, name, "opsd_2019_L6")


def test_tolerance_constants_match_record_file():
    path = ROOT / "notes" / "prepared" / "m27b" / "tolerance.json"
    if not path.exists():
        pytest.skip("the tolerance file of the record comparison is not in this checkout")
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest().startswith("bd89b272")
    record = json.loads(data)
    assert record["rel"] == REL
    for unit, scale in SCALE.items():
        assert record["units"][unit] == scale


def test_within_helper():
    s = 1.0
    zero = np.zeros(1)
    assert within(zero + 3.0, zero + 3.0, s).all()
    # Literal offsets, so a changed REL cannot move them: half, exactly one and two tolerances.
    assert within(zero, zero + 1e-9, s).all()
    assert within(zero, zero + 2e-9, s).all()
    assert not within(zero, zero + 4e-9, s).any()
    nan = np.full(1, np.nan)
    assert within(nan, nan, s).all()
    assert not within(nan, zero + 1.0, s).any()
    assert not within(zero + 1.0, nan, s).any()
