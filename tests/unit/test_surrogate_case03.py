"""Tests for the Case 03 surrogate parameters, simulator and CLI entry."""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from abforensics.cli import _cmd_simulate_case03, main
from abforensics.simulation.surrogate_case03 import (
    LOAD_COLUMN,
    PARAMS_CANONICAL_SHA256,
    PARAMS_RELPATH,
    fit_residual_acf,
    hour_of_week,
    load_params,
    simulate_load,
    simulate_residual,
)

ROOT = Path(__file__).resolve().parents[2]


def params() -> dict:
    return load_params(ROOT / PARAMS_RELPATH)


def test_committed_params_load_and_hash():
    data = params()
    assert data["p"] == 74
    assert len(data["h"]) == 168
    assert data["seed"] == 779691570
    assert b"\r" not in (ROOT / PARAMS_RELPATH).read_bytes()


def test_changed_coefficient_is_rejected(tmp_path):
    data = params()
    data["coefficients"][0] += 1e-12
    path = tmp_path / "p.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError):
        load_params(path)


def test_recursion_matches_its_definition():
    small = {
        "p": 2,
        "coefficients": [0.5, -0.2],
        "intercept": 0.01,
        "residual_sd": 1.0,
        "h": [0.0] * 168,
    }
    got = simulate_residual(small, 50, 2000, np.random.default_rng(1))
    e = np.random.default_rng(1).normal(0.0, 1.0, 2050)
    r = [0.0] * 2050
    for t in range(2, 2050):
        r[t] = 0.01 + 0.5 * r[t - 1] - 0.2 * r[t - 2] + e[t]
    assert np.allclose(got, r[2000:], atol=1e-12, rtol=0)
    with pytest.raises(ValueError):
        simulate_residual(small, 50, 1999, np.random.default_rng(1))


def test_simulation_is_deterministic_and_shaped():
    data = params()
    a, b = simulate_load(data), simulate_load(data)
    pd.testing.assert_frame_equal(a, b)
    assert not a.equals(simulate_load(data, seed=1))
    assert len(a) == 8760
    assert a["utc_timestamp"].iloc[0] == "2019-01-01T00:00:00Z"
    assert a["utc_timestamp"].iloc[-1] == "2019-12-31T23:00:00Z"
    assert np.isfinite(a["load"]).all() and (a["load"] > 0).all()
    assert (a["source"] == "simulated").all()


def test_simulate_load_pins_known_values():
    load = simulate_load(params())["load"]
    np.testing.assert_allclose(load.iloc[0], 45522.00586278685, rtol=1e-9)
    np.testing.assert_allclose(load.iloc[-1], 51065.195365460655, rtol=1e-9)


def test_hour_of_week_follows_berlin_clock_changes():
    stamps = [
        "2019-01-01T00:00Z",
        "2019-03-31T00:00Z",
        "2019-03-31T01:00Z",
        "2019-10-27T00:00Z",
        "2019-10-27T01:00Z",
    ]
    index = pd.DatetimeIndex(pd.to_datetime(stamps, utc=True))
    assert hour_of_week(index).tolist() == [25, 145, 147, 146, 146]


def test_acf_is_none_without_the_slice(tmp_path):
    data = params()
    assert fit_residual_acf(tmp_path / "absent.csv", data, "0" * 64) is None
    other = tmp_path / "other.csv"
    other.write_text("a\n1\n", encoding="utf-8")
    assert fit_residual_acf(other, data, "0" * 64) is None


def test_acf_on_a_series_from_the_model_is_small(tmp_path):
    data = params()
    frame = simulate_load(data, start="2018-01-01T00:00:00Z", seed=7)
    frame = frame[["utc_timestamp", "load"]].rename(columns={"load": LOAD_COLUMN})
    path = tmp_path / "slice.csv"
    frame.to_csv(path, index=False, lineterminator="\n")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    got = fit_residual_acf(path, data, digest)
    assert got is not None and got["n"] == 8560
    assert abs(got["lag_24"]) < 0.05 and abs(got["lag_168"]) < 0.05


def test_cli_case03(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    dest = tmp_path / PARAMS_RELPATH
    dest.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / PARAMS_RELPATH, dest)
    assert _cmd_simulate_case03(tmp_path, None, synthetic=True) == 0
    out = tmp_path / "data/generated/case03_synthetic"
    raw = (out / "load_2019.csv").read_bytes()
    assert b"\r" not in raw and raw.count(b"\n") == 8761
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["residual_acf"] is None
    assert manifest["params_canonical_sha256"] == PARAMS_CANONICAL_SHA256
    assert _cmd_simulate_case03(tmp_path, None) == 2
    assert main(["run", "case01", "--synthetic"]) == 2
    assert main(["oc", "case02", "--synthetic"]) == 2
    assert main(["simulate", "case01", "--synthetic"]) == 2


def test_written_csv_is_platform_stable(tmp_path):
    dest = tmp_path / PARAMS_RELPATH
    dest.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / PARAMS_RELPATH, dest)
    assert _cmd_simulate_case03(tmp_path, None, synthetic=True) == 0
    raw = (tmp_path / "data/generated/case03_synthetic/load_2019.csv").read_bytes()
    assert hashlib.md5(raw).hexdigest()[:12] == "a4f8f42a908a"
    lines = raw.decode("utf-8").split("\n")
    assert lines[1] == "2019-01-01T00:00:00Z,45522.00586,25,simulated"
    assert lines[-2] == "2019-12-31T23:00:00Z,51065.19537,48,simulated"


def test_cli_case03_reports_a_missing_parameter_file(tmp_path):
    assert _cmd_simulate_case03(tmp_path, None, synthetic=True) == 1
