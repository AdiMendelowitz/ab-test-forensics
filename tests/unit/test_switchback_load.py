"""Tests for the Case 03 switchback generator, its per-estimator truths and its command line.

Every expected value comes from the design specification (a quoted figure), a hand case, a closed
form or a plain-loop second implementation, never from a second call of the code under test.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from abforensics.simulation import switchback_load as sbl
from abforensics.simulation.surrogate_case03 import (
    LOAD_COLUMN,
    PARAMS_RELPATH,
    SURROGATE_SEED,
    hour_of_week,
    load_params,
    simulate_load,
)

ROOT = Path(__file__).resolve().parents[2]
SLICE_2018 = ROOT / "data/raw/opsd/opsd_de_load_2018.csv"
SLICE_2018_SHA256 = "3e69aaee5868ceeeca311b4e51f12e7159fb819e86ec2b386810f17d7c09d25f"


def close(a, b, atol=1e-12, rtol=1e-9):
    return abs(a - b) <= atol + rtol * abs(b)


@pytest.fixture(scope="module")
def surrogate():
    params = load_params(ROOT / PARAMS_RELPATH)
    series = simulate_load(params, seed=SURROGATE_SEED)
    utc = pd.DatetimeIndex(pd.to_datetime(series["utc_timestamp"], utc=True))
    return params, utc, series["load"].to_numpy(dtype=float)


def test_constants_match_the_design():
    assert sbl.CASE_SEED == 2794105013
    assert sbl.OC_SEED == 2959726433
    assert sbl.GAMMA == 0.5
    assert SURROGATE_SEED == 779691570
    config = sbl.SwitchbackConfig()
    assert (config.L, config.k, config.delta, config.rho) == (6, 4, 0.02, 0.5)
    assert config.washouts == (0, 4)
    for bad in (
        {"L": 0},
        {"k": 0},
        {"delta": 1.0},
        {"rho": 1.5},
        {"gamma": 0.0},
        {"washouts": (6,)},
    ):
        with pytest.raises(ValueError):
            sbl.SwitchbackConfig(**bad)
    sbl.SwitchbackConfig(delta=0.0)


def test_epoch_layout_matches_the_design():
    expected = {1: 8758, 2: 4378, 4: 2188, 6: 1458, 12: 728, 24: 363}
    for length, count in expected.items():
        layout = sbl.epoch_layout(8760, length)
        sizes = np.bincount(layout.epoch_id)
        assert layout.n_epochs == count == len(sizes)
        assert sizes[0] == sizes[-1] == 2 * length
        assert (sizes[1:-1] == length).all()
    layout = sbl.epoch_layout(12, 2)
    assert layout.points.tolist() == [1, 5, 7, 9]
    assert layout.epoch_position.tolist() == [1, 2, 3, 4, 1, 2, 1, 2, 1, 2, 3, 4]
    with pytest.raises(ValueError):
        sbl.epoch_layout(10, 4)
    with pytest.raises(ValueError):
        sbl.epoch_layout(12, 4)


def test_epoch_assign_follows_the_seed_rule():
    result = sbl.epoch_assign(8760, 6, 2794105013)
    coins = np.random.default_rng(np.random.SeedSequence(2794105013)).random(1458) < 0.5
    assert (result.coins == coins).all()
    assert (result.a == coins[result.layout.epoch_id]).all()
    assert int(coins.sum()) == 723
    ss = np.random.SeedSequence(2959726433, spawn_key=(6, 0))
    other = np.random.default_rng(np.random.SeedSequence(2959726433, spawn_key=(6, 0)))
    assert (sbl.epoch_assign(8760, 6, ss).coins == (other.random(1458) < 0.5)).all()
    for p in (0, 1, -0.1, 1.5):
        with pytest.raises(ValueError):
            sbl.epoch_assign(8760, 6, 1, p=p)


def test_repayment_weights():
    assert np.allclose(
        sbl.repayment_weights(4), [8 / 15, 4 / 15, 2 / 15, 1 / 15], atol=1e-15, rtol=0
    )
    assert sbl.repayment_weights(1).tolist() == [1.0]
    for k in (1, 2, 4):
        assert abs(sbl.repayment_weights(k).sum() - 1) < 1e-15


def loop_x(load, a, delta, rho, k, gamma=0.5):
    g = [gamma**j for j in range(1, k + 1)]
    g = [v / sum(g) for v in g]
    out = []
    for t in range(len(load)):
        x = load[t] * (1 - delta * a[t])
        for j in range(1, k + 1):
            if t - j >= 0:
                x += rho * delta * g[j - 1] * load[t - j] * a[t - j]
        out.append(x)
    return np.array(out)


def test_intervention_matches_its_definition():
    rng = np.random.default_rng(5)
    load = rng.uniform(50.0, 150.0, 30)
    a = rng.integers(0, 2, 30)
    x = sbl.apply_intervention(load, a, delta=0.05, rho=0.7, k=4)
    assert np.allclose(x, loop_x(load, a, 0.05, 0.7, 4), atol=1e-12, rtol=0)
    no_rebound = sbl.apply_intervention(load, a, delta=0.05, rho=0.0, k=4)
    assert np.allclose(no_rebound, load * (1 - 0.05 * a), atol=1e-12, rtol=0)
    assert (sbl.apply_intervention(load, np.zeros(30), delta=0.05, rho=0.7, k=4) == load).all()
    first = np.zeros(30)
    first[0] = 1
    x = sbl.apply_intervention(load, first, delta=0.05, rho=0.7, k=4)
    assert close(x[1], load[1] + 0.7 * 0.05 * (8 / 15) * load[0])


def test_tau_0_is_constant_and_rho_zero_identities():
    load = np.random.default_rng(6).uniform(50.0, 150.0, 30)
    for delta, rounded in ((0.01, -0.01005), (0.02, -0.02020), (0.05, -0.05129)):
        for hour in range(5, 31):
            a = np.zeros(30)
            a[hour - 1] = 1
            x = sbl.apply_intervention(load, a, delta=delta, rho=0.5, k=4)
            assert close(np.log(x[hour - 1] / load[hour - 1]), np.log(1 - delta))
        assert abs(np.log(1 - delta) - rounded) < 5e-6
    layout = sbl.epoch_layout(30, 5)
    truths = sbl.estimator_truths(load, layout, k=4, w=0, delta=0.02, rho=0.0)
    assert close(truths["ref_tau_1"], 0.0)
    assert close(truths["ref_tau_p"], truths["ref_tau_0"])
    zero = sbl.estimator_truths(load, layout, k=4, w=0, delta=0.0, rho=0.5)
    assert all(v == 0 for v in zero.values() if v is not None)


def test_flat_series_figures():
    layout = sbl.epoch_layout(48, 6)
    cell = {"k": 4, "w": 0, "delta": 0.02, "rho": 0.5}
    truths = sbl.estimator_truths(np.ones(48), layout, **cell)
    assert close(truths["ref_tau_p"], np.log(1 - 0.02 + 0.5 * 0.02))
    assert abs(truths["ref_tau_p"] - (-0.010050)) < 5e-7
    assert abs(truths["ref_tau_1"] - 0.0043176) < 1e-7
    full = sbl.estimator_truths(np.ones(48), layout, **{**cell, "rho": 1.0})
    assert close(full["ref_tau_p"], 0.0)

    def outcomes(prev, own):
        a = np.array([prev] * 6 + [own] * 6)
        return np.log(sbl.apply_intervention(np.ones(12), a, delta=0.02, rho=0.5, k=4))[6:]

    treated = (outcomes(0, 1) + outcomes(1, 1)) / 2
    control = (outcomes(0, 0) + outcomes(1, 0)) / 2
    gap = treated - control
    assert abs(gap.mean() - (-0.012954)) < 5e-7
    assert abs(gap[4:].mean() - (-0.010050)) < 5e-7


def second_truths(load, layout, k, w, delta, rho):
    """Plain-loop truths: explicit assignment paths, outcomes through apply_intervention."""
    n, length = layout.T, layout.L
    pos, eid = layout.epoch_position, layout.epoch_id

    def contrast(treated, hour):
        a = np.zeros(n)
        for s in treated:
            a[s - 1] = 1
        x = sbl.apply_intervention(load, a, delta=delta, rho=rho, k=k)
        return np.log(x[hour - 1]) - np.log(load[hour - 1])

    def mean(values):
        return sum(values) / len(values)

    cp = {t: contrast(range(t - k, t + 1), t) for t in range(k + 1, n + 1)}
    c1 = {
        (s, j): contrast(range(s - k, s - j + 1), s)
        for s in range(k + 1, n + 1)
        for j in range(1, k + 1)
    }
    weight = {t: 0.5 ** len(set(eid[t - k - 1 : t])) for t in cp}
    retained = mean([cp[t] for t in cp if pos[t - 1] > w])
    exit_hours = [s for s in range(1, n + 1) if eid[s - 1] >= 1 and pos[s - 1] <= k]
    return {
        "E-A": mean(list(cp.values())),
        "E-B": retained,
        "E-C": retained,
        "E-D": retained,
        "E-E-hour": mean(list(cp.values())),
        "E-E-period": mean([cp[t] for t in cp if t > length]) if k <= length else None,
        "E-F": sum(weight[t] * cp[t] for t in cp) / sum(weight.values()),
        "E-G": np.log(1 - delta),
        "E-H": mean([c1[(s, pos[s - 1])] for s in exit_hours]) if k <= length else None,
        "ref_tau_0": np.log(1 - delta),
        "ref_tau_p": mean(list(cp.values())),
        "ref_tau_1": mean(
            [c1[(t + j, j)] for t in range(k + 1, n - k + 1) for j in range(1, k + 1)]
        ),
    }


def test_truths_match_a_second_implementation():
    load = np.exp(np.random.default_rng(7).normal(10.0, 0.2, 48))
    for length in (2, 4):
        layout = sbl.epoch_layout(48, length)
        for k in (1, 2, 4):
            for w in (0, 1):
                got = sbl.estimator_truths(load, layout, k=k, w=w, delta=0.02, rho=0.5)
                want = second_truths(load, layout, k, w, 0.02, 0.5)
                assert list(got) == [*sbl.ESTIMATOR_IDS, "ref_tau_0", "ref_tau_p", "ref_tau_1"]
                for key, value in want.items():
                    if value is None:
                        assert got[key] is None, (length, k, w, key)
                    else:
                        assert close(got[key], value), (length, k, w, key)
    with pytest.raises(ValueError):
        sbl.estimator_truths(load, sbl.epoch_layout(48, 4), k=2, w=4, delta=0.02, rho=0.5)
    with pytest.raises(ValueError):
        sbl.estimator_truths(load[:40], sbl.epoch_layout(48, 4), k=2, w=0, delta=0.02, rho=0.5)
    layout = sbl.epoch_layout(48, 4)
    for k in (1, 2, 4):
        paths = []
        for period in range(2, 13):
            a = np.zeros(48)
            a[(period - 2) * 4 : period * 4] = 1
            x = sbl.apply_intervention(load, a, delta=0.02, rho=0.5, k=k)
            hours = slice((period - 1) * 4, period * 4)
            path = np.log(x[hours] / load[hours])
            tau = sbl.tau_p_contrast(load, delta=0.02, rho=0.5, k=k)[hours]
            assert np.allclose(path, tau, atol=1e-12, rtol=0)
            paths.extend(path)
        truth = sbl.estimator_truths(load, layout, k=k, w=0, delta=0.02, rho=0.5)
        assert close(truth["E-E-period"], sum(paths) / len(paths))


def test_exposure_columns_by_hand():
    layout = sbl.epoch_layout(12, 2)
    hours = np.arange(1, 13)
    a = np.array([1, 0, 1, 1])[layout.epoch_id]
    assert a.tolist() == [1, 1, 1, 1, 0, 0, 1, 1, 1, 1, 1, 1]
    cols = sbl.exposure_columns(a, layout, 2)
    assert hours[cols["window_treated"]].tolist() == [3, 4, 9, 10, 11, 12]
    assert not cols["window_control"].any()
    assert cols["prev_run"].tolist() == [0, 1, 2, 2, 2, -1, -2, 1, 2, 2, 2, 2]
    a = np.array([1, 0, 0, 1])[layout.epoch_id]
    cols = sbl.exposure_columns(a, layout, 2)
    assert hours[cols["window_treated"]].tolist() == [3, 4, 11, 12]
    assert hours[cols["window_control"]].tolist() == [7, 8]
    assert cols["prev_run"].tolist() == [0, 1, 2, 2, 2, -1, -2, -2, -2, 1, 2, 2]
    assert cols["window_epochs"][2:].tolist() == [1, 1, 2, 2, 2, 2, 2, 2, 1, 1]
    assert cols["window_epochs"][:2].tolist() == [0, 0]


def at(*stamps):
    utc = pd.DatetimeIndex(pd.to_datetime(list(stamps), utc=True))
    return sbl.baseline_hour_of_week(utc, np.arange(168.0)).tolist()


def test_baseline():
    utc = pd.date_range("2019-01-07", periods=336, freq="h", tz="UTC")
    load = np.exp(hour_of_week(utc) / 100)
    assert np.allclose(sbl.fit_baseline(utc, load), np.arange(168) / 100, atol=1e-12, rtol=0)
    with pytest.raises(ValueError):
        sbl.fit_baseline(utc[:100], load[:100])
    assert at("2019-01-01T00:00:00Z") == [25]
    assert at("2019-03-31T00:00:00Z", "2019-03-31T01:00:00Z", "2019-03-31T02:00:00Z") == [
        145,
        147,
        148,
    ]
    assert at("2019-10-27T00:00:00Z", "2019-10-27T01:00:00Z", "2019-10-27T02:00:00Z") == [
        146,
        146,
        147,
    ]


@pytest.mark.skipif(
    not SLICE_2018.is_file()
    or hashlib.sha256(SLICE_2018.read_bytes()).hexdigest() != SLICE_2018_SHA256,
    reason="the 2018 slice with the recorded sha256 is not present",
)
def test_baseline_matches_the_committed_profile():
    raw = pd.read_csv(SLICE_2018, usecols=["utc_timestamp", LOAD_COLUMN])
    utc = pd.DatetimeIndex(pd.to_datetime(raw["utc_timestamp"], utc=True))
    fitted = sbl.fit_baseline(utc, raw[LOAD_COLUMN].to_numpy(dtype=float))
    committed = np.asarray(load_params(ROOT / PARAMS_RELPATH)["h"])
    assert np.allclose(fitted, committed, rtol=1e-9, atol=0)


COLUMNS = [
    "utc_timestamp", "hour", "load", "epoch_id", "epoch_position", "a", "x", "y", "h", "r",
    "window_treated", "window_control", "window_epochs", "prev_run", "source",
]  # fmt: skip


def test_simulation_shape_and_identities(surrogate):
    params, utc, load = surrogate
    config = sbl.SwitchbackConfig()
    frame, manifest = sbl.simulate_switchback_load(
        config, 2794105013, utc=utc, load=load, h=params["h"], source="simulated"
    )
    coins = np.random.default_rng(np.random.SeedSequence(2794105013)).random(1458) < 0.5
    assert len(frame) == 8760
    assert frame.columns.tolist() == COLUMNS
    assert (frame["a"].to_numpy() == coins[frame["epoch_id"].to_numpy()]).all()
    assert set(frame["a"]) == {0, 1}
    x = sbl.apply_intervention(frame["load"], frame["a"], delta=0.02, rho=0.5, k=4)
    assert np.allclose(frame["x"], x, atol=1e-12, rtol=0)
    assert np.allclose(frame["r"], frame["y"] - frame["h"], atol=1e-12, rtol=0)
    assert np.allclose(frame["y"], np.log(frame["x"]), atol=1e-12, rtol=0)
    assert frame["utc_timestamp"].iloc[0] == "2019-01-01T00:00:00Z"
    assert list(manifest) == [
        "case", "source", "intervention", "config", "seed", "seed_role", "series_seed", "hours",
        "n_epochs", "treated_epochs", "treated_hours", "truths", "columns",
    ]  # fmt: skip
    assert manifest["n_epochs"] == 1458 and manifest["hours"] == 8760
    assert manifest["treated_epochs"] == int(coins.sum()) == 723
    assert manifest["treated_hours"] == int(frame["a"].sum())
    assert manifest["seed"] == 2794105013 and manifest["series_seed"] == 779691570
    assert manifest["columns"] == COLUMNS
    assert sorted(manifest["truths"]) == ["0", "4"]
    layout = sbl.epoch_layout(8760, 6)
    for w in (0, 4):
        truths = sbl.estimator_truths(load, layout, k=4, w=w, delta=0.02, rho=0.5)
        for key, value in truths.items():
            stored = manifest["truths"][str(w)][key]
            assert stored == (None if value is None else float(f"{value:.10g}"))
    json.dumps(manifest, allow_nan=False)
    ss = np.random.SeedSequence(2959726433, spawn_key=(6, 0))
    _, other = sbl.simulate_switchback_load(
        config, ss, utc=utc, load=load, h=params["h"], source="opsd"
    )
    assert other["seed"] == {"entropy": 2959726433, "spawn_key": [6, 0]}
    assert other["series_seed"] is None


def sig_digits(field):
    mantissa = field.lower().split("e")[0].lstrip("-").replace(".", "").lstrip("0")
    return len(mantissa)


def manifest_state(root):
    folder = root / "data/manifests"
    return sorted(p.name for p in folder.iterdir()), hashlib.sha256(
        (folder / "case03.json").read_bytes()
    ).hexdigest()


def stage(root, params=True):
    (root / "data/manifests").mkdir(parents=True)
    shutil.copy(ROOT / "data/manifests/case03.json", root / "data/manifests/case03.json")
    if params:
        (root / PARAMS_RELPATH).parent.mkdir(parents=True)
        shutil.copy(ROOT / PARAMS_RELPATH, root / PARAMS_RELPATH)


def test_cmd_simulate(tmp_path, capsys, surrogate):
    params, utc, load = surrogate
    stage(tmp_path)
    before = manifest_state(tmp_path)
    assert sbl.cmd_simulate(tmp_path, None, synthetic=True) == 0
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 3
    assert "source=simulated" in lines[0] and "epochs=1458 treated_epochs=723" in lines[0]
    assert lines[0].endswith("wrote data/generated/case03_synthetic/ (hours=8,760)")
    assert "E-G -0.020203" in lines[1]
    assert (
        lines[2] == "switchback manifest: data/generated/case03_synthetic/switchback_manifest.json"
    )
    assert manifest_state(tmp_path) == before
    folder = tmp_path / "data/generated/case03_synthetic"
    raw = (folder / "switchback.csv").read_bytes()
    assert b"\r" not in raw and raw.count(b"\n") == 8761
    table = pd.read_csv(folder / "switchback.csv", dtype=str)
    for name in table.columns.drop(["utc_timestamp", "source"]):
        assert max(sig_digits(v) for v in table[name]) <= 10, name
    coins = np.random.default_rng(np.random.SeedSequence(2794105013)).random(1458) < 0.5
    layout = sbl.epoch_layout(8760, 6)
    x = sbl.apply_intervention(load, coins[layout.epoch_id], delta=0.02, rho=0.5, k=4)
    assert np.allclose(table["x"].astype(float), x, rtol=1e-9, atol=0)
    stored = json.loads((folder / "switchback_manifest.json").read_text(encoding="utf-8"))
    assert stored["truths"]["0"]["E-G"] == float(f"{np.log(0.98):.10g}")
    again = (folder / "switchback_manifest.json").read_bytes()
    assert b"\r" not in again
    assert sbl.cmd_simulate(tmp_path, None, synthetic=True) == 0
    assert (folder / "switchback_manifest.json").read_bytes() == again
    assert (folder / "switchback.csv").read_bytes() == raw
    capsys.readouterr()
    assert sbl.cmd_simulate(tmp_path, None, synthetic=False) == 2
    err = capsys.readouterr().err
    assert "scripts/fetch_opsd.py" in err and "case03_2019.json" in err
    assert sbl.cmd_simulate(tmp_path, 1, synthetic=False) == 2
    assert "takes --seed only with --synthetic" in capsys.readouterr().err
    series = pd.DataFrame({"utc_timestamp": utc.strftime("%Y-%m-%dT%H:%M:%SZ"), LOAD_COLUMN: load})
    slice_path = tmp_path / "data/raw/opsd/opsd_de_load_2019.csv"
    slice_path.parent.mkdir(parents=True)
    series.to_csv(slice_path, index=False, lineterminator="\n", float_format="%.10g")
    digest = hashlib.sha256(slice_path.read_bytes()).hexdigest()
    info = {"year": 2019, "row_count": 8760, "slice_sha256": digest}
    (tmp_path / "data/manifests/case03_2019.json").write_text(json.dumps(info), encoding="utf-8")
    before = manifest_state(tmp_path)
    assert sbl.cmd_simulate(tmp_path, None, synthetic=False) == 0
    assert "source=opsd" in capsys.readouterr().out
    assert manifest_state(tmp_path) == before
    real = json.loads((tmp_path / "data/generated/case03/switchback_manifest.json").read_text())
    assert real["source"] == "opsd" and real["series_seed"] is None
    info["slice_sha256"] = "0" * 64
    (tmp_path / "data/manifests/case03_2019.json").write_text(json.dumps(info), encoding="utf-8")
    assert sbl.cmd_simulate(tmp_path, None, synthetic=False) == 2
    assert "slice_sha256" in capsys.readouterr().err
    got_utc, got_load, got_h, source = sbl.load_series(tmp_path, synthetic=True)
    assert len(got_utc) == len(got_load) == 8760 and source == "simulated"
    assert (got_h == np.asarray(params["h"])).all()
    empty = tmp_path / "empty"
    stage(empty, params=False)
    assert sbl.cmd_simulate(empty, None, synthetic=True) == 1
    assert "case03_2018.json" in capsys.readouterr().err


def test_frame_columns_pinned(surrogate):
    params, utc, load = surrogate
    config = sbl.SwitchbackConfig()
    frame, _ = sbl.simulate_switchback_load(
        config, 2794105013, utc=utc, load=load, h=params["h"], source="simulated"
    )
    h = np.asarray(params["h"])
    # Europe/Berlin hour of week by hand: 2019-01-01T00Z is Tuesday 01:00 local (25),
    # 2019-03-31T01Z is Sunday 03:00 summer time (147),
    # 2019-10-27T01Z is Sunday 02:00 winter time (146).
    pinned = (
        (0, "2019-01-01T00:00:00Z", 25),
        (2137, "2019-03-31T01:00:00Z", 147),
        (7177, "2019-10-27T01:00:00Z", 146),
    )
    for row, stamp, key in pinned:
        assert frame["utc_timestamp"].iloc[row] == stamp
        assert frame["h"].iloc[row] == h[key]
    assert (frame["h"].to_numpy() == h[hour_of_week(utc)]).all()
    assert (frame["hour"].to_numpy() == np.arange(1, 8761)).all()
    layout = sbl.epoch_layout(8760, 6)
    assert (frame["epoch_id"].to_numpy() == layout.epoch_id).all()
    assert (frame["epoch_position"].to_numpy() == layout.epoch_position).all()
    assert frame["epoch_position"].min() == 1 and frame["epoch_position"].max() == 12
    exposure = sbl.exposure_columns(frame["a"].to_numpy(), layout, 4)
    for name, values in exposure.items():
        assert (frame[name].to_numpy() == np.asarray(values)).all(), name


def test_synthetic_seed_and_slice_year(tmp_path, capsys, surrogate):
    params, utc, load = surrogate
    stage(tmp_path)
    assert sbl.cmd_simulate(tmp_path, 1, synthetic=True) == 0
    folder = tmp_path / "data/generated/case03_synthetic"
    stored = json.loads((folder / "switchback_manifest.json").read_text(encoding="utf-8"))
    assert stored["series_seed"] == 1
    first = pd.read_csv(folder / "switchback.csv")["load"].iloc[0]
    assert not close(first, load[0])
    assert close(first, simulate_load(params, seed=1)["load"].iloc[0], rtol=1e-9)
    capsys.readouterr()
    series = pd.DataFrame({"utc_timestamp": utc.strftime("%Y-%m-%dT%H:%M:%SZ"), LOAD_COLUMN: load})
    slice_path = tmp_path / "data/raw/opsd/opsd_de_load_2019.csv"
    slice_path.parent.mkdir(parents=True)
    series.to_csv(slice_path, index=False, lineterminator="\n", float_format="%.10g")
    digest = hashlib.sha256(slice_path.read_bytes()).hexdigest()
    info = {"year": 2018, "row_count": 8760, "slice_sha256": digest}
    (tmp_path / "data/manifests/case03_2019.json").write_text(json.dumps(info), encoding="utf-8")
    assert sbl.cmd_simulate(tmp_path, None, synthetic=False) == 2
    assert "does not hold 2019" in capsys.readouterr().err


def test_coin_probability_other_than_half():
    got = sbl.epoch_assign(8760, 6, 2794105013, p=0.9)
    want = np.random.default_rng(np.random.SeedSequence(2794105013)).random(1458) < 0.9
    assert (got.coins == want).all()
    assert 0.85 < want.mean() < 0.95
