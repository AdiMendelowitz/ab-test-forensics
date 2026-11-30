"""Tests for scripts/fit_surrogate_case03.py: synthetic fixtures and the real refit if present."""

from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from abforensics.simulation.surrogate_case03 import PARAMS_RELPATH, load_params

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "fit_surrogate_case03", ROOT / "scripts" / "fit_surrogate_case03.py"
)
fit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fit)


@pytest.fixture(scope="module")
def committed() -> dict:
    return load_params(ROOT / PARAMS_RELPATH)


def test_fit_recovers_a_known_ar2():
    n = 8760
    utc = pd.date_range("2018-01-01T00:00:00Z", periods=n, freq="h", tz="UTC")
    shocks = np.random.default_rng(3).normal(0.0, 0.05, size=n)
    r = [0.0, 0.0]
    for t in range(2, n):
        r.append(0.5 * r[t - 1] - 0.2 * r[t - 2] + shocks[t])
    out = fit.fit_fixed_p(utc, np.exp(10.0 + np.array(r)), p=2)
    assert out["p"] == 2 and out["n"] == 8560
    assert abs(out["coefficients"][0] - 0.5) < 0.05
    assert abs(out["coefficients"][1] + 0.2) < 0.05


def test_compare_identical_agrees_bit_identical(committed):
    result = fit.compare(copy.deepcopy(committed), committed)
    assert result["agree"] is True and result["bit_identical"] is True


def test_compare_flags_a_perturbed_coefficient(committed):
    s = max(abs(v) for v in committed["coefficients"])
    worse = copy.deepcopy(committed)
    worse["coefficients"][0] += 1e-8 * s
    result = fit.compare(worse, committed)
    assert result["agree"] is False and result["ar"]["failed"] == 1
    within = copy.deepcopy(committed)
    within["coefficients"][0] += 1e-10 * s
    result = fit.compare(within, committed)
    assert result["agree"] is True and result["bit_identical"] is False


def test_compare_flags_a_perturbed_hour_mean(committed):
    worse = copy.deepcopy(committed)
    worse["h"][0] *= 1 + 1e-8
    assert fit.compare(worse, committed)["h"]["failed"] == 1


def test_compare_requires_equal_n_and_p(committed):
    other = copy.deepcopy(committed)
    other["p"] = 73
    assert fit.compare(other, committed)["agree"] is False


def test_cli_refuses_a_wrong_slice(tmp_path, capsys):
    path = tmp_path / "tiny.csv"
    path.write_text("utc_timestamp,DE_load_actual_entsoe_transparency\n2018-01-01T00:00:00Z,1\n")
    assert fit.main(["--slice", str(path)]) == 2
    assert "FIT RESULT: REFUSED" in capsys.readouterr().out


def test_refit_reproduces_the_committed_parameters(committed):
    manifest = json.loads((ROOT / "data/manifests/case03.json").read_text(encoding="utf-8"))
    path = ROOT / manifest["slice_file"]
    if not path.is_file():
        pytest.skip(f"slice {manifest['slice_file']} is missing")
    if hashlib.sha256(path.read_bytes()).hexdigest() != manifest["slice_sha256"]:
        pytest.skip(f"slice {manifest['slice_file']} differs from the manifest slice_sha256")
    utc, load = fit.slice_frame(path)
    assert fit.compare(fit.fit_fixed_p(utc, load, committed["p"]), committed)["agree"] is True
