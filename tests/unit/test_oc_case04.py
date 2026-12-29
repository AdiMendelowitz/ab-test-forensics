"""Tests of the Case 04 operating-characteristic harness. All data are simulated.

Grids here are tiny and use test seeds, so no number is a result.
"""

from __future__ import annotations

import copy
import dataclasses
import importlib.util
import json
import math
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml
from scipy import integrate, stats

from abforensics import cli
from abforensics.inference import daily_trend as dt
from abforensics.inference import time_block as tb
from abforensics.simulation import daily_panel as dp
from abforensics.simulation import oc_case04 as oc

ROOT = Path(__file__).resolve().parents[2]
FOLDER = "04_effect_that_changed_every_day"
CONFIG_PATH = ROOT / "case_studies" / FOLDER / "config.yaml"
BASELINE_SHA = "c03fa2bd8f311870286f6c6a531a58d21a2e988ea8398401faca60f128a36bc6"
FULL = {
    "case": "case04",
    "seed": 4112286184,
    "panel": {
        "users": 1000,
        "sigma_u2": 1.0,
        "sigma_e2": 1.0,
        "phi": 0.52,
        "weekly_amplitude": 0.5,
        "buckets": 50,
    },
    "operating_characteristics": {
        "seed": 805709341,
        "replicates": 5000,
        "e_d_replicates": 5000,
        "relabellings": 999,
        "flag_mc_se": 3.0,
        "wall_ceiling_seconds": 28800,
        "effect_sizes": [0.1, 0.2, 0.4],
        "log_sd": 1.0,
        "phi": [-0.3, 0.0, 0.3, 0.7],
        "weekly_amplitude": [1.0],
        "sigma_h2": [0.001, 0.004],
        "sweep_users": [20, 50, 100, 200, 500, 1000],
    },
}
SMALL = oc.Design(
    seed_case=11,
    base=dp.DailyPanelConfig(8, 1.0, 1.0, 0.52, 0.5, 5),
    oc_seed=12,
    replicates=4,
    e_d_replicates=2,
    relabellings=19,
    flag_mc_se=3.0,
    wall_ceiling_seconds=10_000,
    effect_sizes=(0.2,),
    log_sd=1.0,
    phi=(0.3,),
    weekly_amplitude=(1.0,),
    sigma_h2=(0.004,),
    sweep_users=(6, 8),
)
TABLES = (
    "oc_truths.csv",
    "oc_cells.csv",
    "oc_counts.csv",
    "oc_paired.csv",
    "oc_scores.csv",
    "oc_daily_contrasts.csv",
    "oc_daily_cov.csv",
)


@pytest.fixture(autouse=True)
def quick_timing(monkeypatch):
    monkeypatch.setattr(oc, "PILOT_REPLICATES", 1)


@pytest.fixture(scope="module")
def record(tmp_path_factory):
    folder = tmp_path_factory.mktemp("record")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(oc, "PILOT_REPLICATES", 1)
        assert oc.run_grid(folder, SMALL) == 0
    return folder


def tables(folder):
    return {name: (folder / name).read_bytes() for name in TABLES}


def units(design=SMALL):
    return {u.name: u for u in oc.catalogue(design)}


def parts(folder):
    return sorted(p.name for p in (folder / "parts").glob("*.parquet"))


AA = "aa_" + "[0-9a-f]" * 16  # the parts of aa only, not of aa_amp or aa_phi


def test_u1_load_design_accepts_the_full_design_and_rejects_changes():
    design = oc.load_design(copy.deepcopy(FULL))
    assert design.e_d_replicates == 5000 and design.effect_sizes == (0.1, 0.2, 0.4)
    changes = [
        ("seed", None, 1),
        ("case", None, "case03"),
        ("panel", "users", 500),
        ("panel", "phi", 0.5),
        ("panel", "buckets", 10),
        ("operating_characteristics", "seed", 1),
        ("operating_characteristics", "replicates", 4000),
        ("operating_characteristics", "e_d_replicates", 4000),
        ("operating_characteristics", "e_d_replicates", 3000),
        ("operating_characteristics", "e_d_replicates", 6000),
        ("operating_characteristics", "relabellings", 99),
        ("operating_characteristics", "flag_mc_se", 2.0),
        ("operating_characteristics", "wall_ceiling_seconds", 36000),
        ("operating_characteristics", "effect_sizes", [0.1, 0.3, 0.4]),
        ("operating_characteristics", "effect_sizes", [0.1, 0.4]),
        ("operating_characteristics", "log_sd", 0.5),
        ("operating_characteristics", "phi", [-0.3, 0.3, 0.7]),
        ("operating_characteristics", "weekly_amplitude", [2.0]),
        ("operating_characteristics", "sigma_h2", [0.001]),
        ("operating_characteristics", "sweep_users", [20, 50]),
        ("operating_characteristics", "extra", 1),
    ]
    for block, key, value in changes:
        config = copy.deepcopy(FULL)
        if key is None:
            config[block] = value
        else:
            config[block][key] = value
        with pytest.raises(ValueError, match=key or block):
            oc.load_design(config)
    missing = copy.deepcopy(FULL)
    del missing["operating_characteristics"]["e_d_replicates"]
    with pytest.raises(ValueError, match="e_d_replicates"):
        oc.load_design(missing)


def test_u1_committed_config_loads():
    assert oc.load_design(yaml.safe_load(CONFIG_PATH.read_text("utf-8"))).replicates == 5000


def test_u2_catalogue_of_the_full_design():
    found = oc.catalogue(oc.load_design(copy.deepcopy(FULL)))
    want = ["aa"]
    for shape in "linear concave2 concave3 changepoint decay constant weekday ushape".split():
        want += [f"effect_{shape}_s{size}" for size in (0.1, 0.2, 0.4)]
    want += [f"aa_phi_{v}" for v in (-0.3, 0.0, 0.3, 0.7)]
    want += ["aa_amp_1.0", "armday_0.001", "armday_0.004", "userweekday"]
    want += [f"sweep_n{n}" for n in (20, 50, 100, 200, 500)]
    want += [f"heavy_n{n}" for n in (20, 50, 100, 200, 500, 1000)]
    assert [u.name for u in found] == want and len(want) == 44
    assert sum("E-D" in u.estimators for u in found) == 33
    for u in found:
        if "E-C" in u.estimators:
            assert u.config.users >= 500
        if u.name.startswith(("sweep_", "heavy_")):
            assert u.estimators == (("E-B", "E-C") if u.config.users >= 500 else ("E-B",))
    by_name = {u.name: u for u in found}
    assert by_name["userweekday"].config.tau2 == 2.0 and by_name["userweekday"].config.phi == 0.0
    assert by_name["heavy_n20"].config.log_sd == 1.0 and by_name["sweep_n20"].config.log_sd is None


def test_u3_replicate_does_not_depend_on_order_or_jobs(tmp_path):
    sequence = oc.relabelling_sequence(12, 3)
    assert sequence.spawn_key == (3, 100)
    children = np.random.SeedSequence(12, spawn_key=(3,)).spawn(5)
    assert sequence.spawn_key not in [c.spawn_key for c in children]
    assert oc.panel_sequence(12, 3).spawn_key == (3,)
    unit = units()["aa"]
    alone = pd.DataFrame(oc.evaluate_replicate(unit, 3, SMALL))
    for other in ("userweekday", "aa"):
        oc.evaluate_replicate(units()[other], 0, SMALL)
    pd.testing.assert_frame_equal(alone, pd.DataFrame(oc.evaluate_replicate(unit, 3, SMALL)))
    for jobs in (1, 2):
        assert oc.run_grid(tmp_path / str(jobs), SMALL, jobs=jobs, only="aa") == 0
    assert tables(tmp_path / "1") == tables(tmp_path / "2")


def test_u4_generator_without_log_sd_is_unchanged():
    config = dp.DailyPanelConfig(**FULL["panel"])
    assert dp.content_sha256(dp.simulate_daily_panel(config, 4112286184)) == BASELINE_SHA


def test_u4_lognormal_transform_and_panel():
    s = 1.0

    def moment(power):
        return integrate.quad(
            lambda z: dp.lognormal_z(z, s) ** power * stats.norm.pdf(z), -12, 14, limit=200
        )[0]

    assert abs(moment(1)) < 1e-8 and abs(moment(2) - 1) < 1e-6
    cfg = dp.DailyPanelConfig(8, 2.0, 1.5, 0.52, 0.5, 5, log_sd=s)
    got = dp.simulate_daily_panel(cfg, 41)
    streams = [np.random.default_rng(c) for c in np.random.SeedSequence(41).spawn(5)]
    a = streams[0].permutation(np.repeat([1, 0], 4))
    alpha = np.sqrt(2.0) * dp.lognormal_z(streams[1].standard_normal(8), s)
    z = dp.lognormal_z(streams[2].standard_normal((8, 14)), s)
    want = []
    for i in range(8):
        e = 0.0
        for t in range(1, 15):
            if t == 1:
                e = math.sqrt(1.5) * z[i, 0]
            else:
                e = 0.52 * e + math.sqrt(1.5 * (1 - 0.52**2)) * z[i, t - 1]
            want.append(alpha[i] + 0.5 * math.sin(2 * math.pi * t / 7) + e)
    assert np.allclose(got["y"], want, rtol=1e-12, atol=1e-12)
    assert got["a"].to_numpy()[::14].tolist() == a.tolist()


def test_u5_replicate_row_equals_direct_calls():
    unit = units()["effect_linear_s0.2"]
    rows = pd.DataFrame(oc.evaluate_replicate(unit, 1, SMALL)).set_index(["estimator", "estimand"])
    delta = dp.true_effect("linear", 0.2)
    truth = dt.estimands(delta)
    frame = dp.simulate_daily_panel(unit.config, oc.panel_sequence(12, 1), delta=delta)
    fits = {
        "E-A": dt.daily_trend_ols(frame),
        "E-B": dt.daily_trend_jackknife(frame, "user_id"),
        "E-C": dt.daily_trend_jackknife(frame, "bucket"),
    }
    for name, fit in fits.items():
        for key in ("b0", "b1", "l8"):
            got, want = rows.loc[(name, key)], getattr(fit, key)
            assert got["status"] == "ok"
            assert math.isclose(got["estimate"], want.estimate, rel_tol=1e-12)
            assert got["covers"] == (want.lower <= truth[key] <= want.upper)
            assert got["reject"] == (want.lower > 0 or want.upper < 0)
        diff = np.array([fit.b0.estimate - truth["b0"], fit.b1.estimate - truth["b1"]])
        joint = rows.loc[(name, "joint")]
        assert joint["ellipse"] == (
            diff @ np.linalg.inv(fit.joint_covariance) @ diff <= fit.joint_q
        )
        rectangle = tb.bonferroni_rectangle(fit.b0, fit.b1)
        assert joint["rectangle"] == tb.rectangle_covers(rectangle, truth["b0"], truth["b1"])
    late = fits["E-B"].l8
    assert rows.loc[("E-B", "l8")]["branch"] == tb.ship_rule(
        late.lower, late.upper, 0.0, direction="benefit"
    )
    test = dt.monotone_trend_test(frame, 19, oc.relabelling_sequence(12, 1))
    got = rows.loc[("E-D", "none")]
    assert got["p_value"] == test.p_value and got["reject"] == (test.p_value <= 0.05)


def hand_rows(estimator, estimand, covers, estimates=None, status=None):
    n = len(covers)
    estimates = [0.0] * n if estimates is None else estimates
    return [
        {
            "replicate": r,
            "estimator": estimator,
            "estimand": estimand,
            "estimate": estimates[r],
            "variance": 1.0,
            "lower": estimates[r] - 1 - r,
            "upper": estimates[r] + 1 + r,
            "covers": covers[r],
            "reject": 0.0,
            "status": "ok" if status is None else status[r],
            "warnings": "",
            "ellipse": np.nan,
            "rectangle": np.nan,
            "branch": "",
            "p_value": np.nan,
        }
        for r in range(n)
    ]


def one_unit(estimators):
    return dataclasses.replace(units()["aa"], estimators=estimators)


def full_rows(estimator, covers, **changes):
    out = []
    for estimand in ("b0", "b1", "l8"):
        out += hand_rows(estimator, estimand, covers, **changes)
    joint = hand_rows(estimator, "joint", [np.nan] * len(covers), status=changes.get("status"))
    for r, row in enumerate(joint):
        row["ellipse"] = row["rectangle"] = covers[r]
    return out + joint


def test_u6_rate_bias_and_bands():
    covers = [1.0] * 37 + [0.0] * 3
    estimates = [0.1 * (r % 5) for r in range(40)]
    frame = pd.DataFrame(full_rows("E-A", covers, estimates=estimates))
    design = dataclasses.replace(SMALL, replicates=40)
    truth = {"b0": 0.05, "b1": 0.0, "l8": 0.0}
    cells, _, _ = oc.summarise_unit(one_unit(("E-A",)), frame, truth, design)
    cell = pd.DataFrame(cells).set_index(["estimand", "measure"])
    got = cell.loc[("b0", "coverage")]
    exact = stats.binomtest(37, 40).proportion_ci(method="exact")
    assert got["value"] == 37 / 40 and got["n_defined"] == 40
    assert math.isclose(got["mc_se"], math.sqrt(37 / 40 * 3 / 40 / 40))
    assert np.allclose([got["ci_low"], got["ci_high"]], [exact.low, exact.high], rtol=1e-9)
    errors = np.array(estimates) - 0.05
    bias = cell.loc[("b0", "bias")]
    assert math.isclose(bias["value"], errors.mean())
    assert math.isclose(bias["mc_se"], errors.std(ddof=1) / math.sqrt(40))
    assert oc.score(0.95, 0.94, 0.96, 0.93, 0.97, 0.01)[:2] == ("hit", "inside")
    assert oc.score(0.95, 0.91, 0.99, 0.93, 0.97, 0.01)[:2] == ("hit", "across")
    assert oc.score(0.80, 0.78, 0.82, 0.93, 0.97, 0.01)[:2] == ("miss", "outside")
    assert oc.score(0.94, 0.92, 0.96, 0.93, 0.97, 0.01)[:2] == ("hit", "across")
    assert math.isclose(oc.score(0.94, 0.92, 0.96, 0.93, 0.97, 0.01)[2], 1.0)
    assert math.isclose(oc.score(0.90, 0.89, 0.91, 0.93, 0.97, 0.01)[2], -3.0)
    assert math.isclose(oc.score(0.99, 0.98, 1.0, 0.93, 0.97, 0.01)[2], -2.0)


def test_u7_paired_differences_and_their_se():
    b = [1.0, 1.0, 1.0, 0.0, 1.0, 1.0]
    c = [1.0, 0.0, 1.0, 0.0, 0.0, 1.0]
    frame = pd.DataFrame(full_rows("E-B", b) + full_rows("E-C", c))
    design = dataclasses.replace(SMALL, replicates=6)
    zero = {"b0": 0.0, "b1": 0.0, "l8": 0.0}
    _, _, paired = oc.summarise_unit(one_unit(("E-B", "E-C")), frame, zero, design)
    got = pd.DataFrame(paired).set_index(["estimand", "measure"]).loc[("b0", "coverage")]
    diff = [x - y for x, y in zip(b, c, strict=True)]
    mean = sum(diff) / 6
    se = math.sqrt(sum((d - mean) ** 2 for d in diff) / 5 / 6)
    assert (got["n_pairs"], got["n_excluded"], got["only_b"], got["only_c"]) == (6, 0, 2, 0)
    assert math.isclose(got["difference"], mean) and math.isclose(got["paired_mc_se"], se)
    unpaired = math.sqrt(np.var(b, ddof=1) / 6 + np.var(c, ddof=1) / 6)
    assert not math.isclose(got["paired_mc_se"], unpaired)


def test_u8_failed_fits_are_counted_and_a_missing_row_raises():
    status = ["ok", "nonfinite", "error", "ok", "ok"]
    covers = [1.0, np.nan, np.nan, 0.0, 1.0]
    rows = full_rows("E-A", covers, status=status)
    design = dataclasses.replace(SMALL, replicates=5)
    zero = {"b0": 0.0, "b1": 0.0, "l8": 0.0}
    unit = one_unit(("E-A",))
    cells, counts, _ = oc.summarise_unit(unit, pd.DataFrame(rows), zero, design)
    count = pd.DataFrame(counts).set_index("estimand").loc["b0"]
    got = (count["attempted"], count["defined"], count["nonfinite"], count["error"])
    assert got == (5, 3, 1, 1) and count["failed"] == 2 and count["excluded_share"] == 0.4
    cell = pd.DataFrame(cells).set_index(["estimand", "measure"]).loc[("b0", "coverage")]
    assert cell["value"] == 2 / 3 and cell["n_defined"] == 3
    with pytest.raises(ValueError, match="rows"):
        oc.summarise_unit(unit, pd.DataFrame(rows[1:]), zero, design)


def test_u9_scores_at_the_band_edges():
    b = b_d = 5000
    half = 3 * math.sqrt(0.0475 / b_d)
    upper = 0.05 + half
    for value in (0.93, 0.97):
        assert oc.score(value, value, value, 0.93, 0.97, 0.003)[0] == "hit"
    for value in (0.9298, 0.9702):
        assert oc.score(value, value, value, 0.93, 0.97, 0.003)[0] == "miss"
    at = oc.score(upper, upper, upper, upper, None, 0.003)
    assert at[0] == "miss" and at[2] == 0
    assert oc.score(upper + 1e-4, upper, 0.2, upper, None, 0.003)[0] == "hit"
    assert oc.score(upper - 1e-4, 0.0, upper - 1e-5, upper, None, 0.003)[:2] == ("miss", "outside")

    def cells(values):
        return [
            {
                "unit": name,
                "estimator": "E-D",
                "estimand": "none",
                "measure": "rejection",
                "value": value,
                "ci_low": value,
                "ci_high": value,
            }
            for name, value in values.items()
        ]

    names = ["aa", "aa_phi_-0.3", "aa_phi_0.0", "aa_phi_0.3", "aa_phi_0.7"]
    names += ["aa_amp_1.0", "userweekday"]
    good = dict.fromkeys(names, 0.05)
    scored = oc.score_table(cells(good), b, b_d, names)
    assert scored[-1]["unit"] == "all" and scored[-1]["result"] == "hit"
    bad = good | {"aa_phi_0.7": upper + 1e-3}
    assert oc.score_table(cells(bad), b, b_d, names)[-1]["result"] == "miss"
    partial = oc.score_table(cells({"aa": 0.05}), b, b_d, names)
    assert [row["unit"] for row in partial] == ["aa"]


def test_u10_analytic_values_by_a_second_implementation():
    t = np.arange(1, 15)
    c = t - 7.5
    phi = 0.52 ** np.abs(t[:, None] - t[None, :])
    x = np.column_stack([np.ones(14), c])
    residual = np.eye(14) - x @ np.linalg.solve(x.T @ x, x.T)
    critical = stats.t.ppf(0.975, 12)

    def rate(direction, cov):
        u = direction / np.linalg.norm(direction)
        root = np.linalg.cholesky(cov)
        q = np.outer(u, u) - critical**2 / 12 * residual
        eig = np.linalg.eigvalsh(root.T @ q @ root)
        ratio = -eig[:-1] / eig[-1]
        assert eig[-1] > 0 and (ratio > -1e-9).all()

        def integrand(theta):
            return np.prod((1 + ratio / math.sin(theta) ** 2) ** -0.5)

        return 2 / math.pi * integrate.quad(integrand, 1e-12, math.pi / 2, limit=200)[0]

    assert abs(rate(c, phi) - 0.241275) <= 5e-7
    assert abs(rate(np.ones(14), 1 + phi) - 0.658591) <= 5e-7
    assert (oc.R1, oc.R0) == (0.241275, 0.658591)
    k = 1 / 500 + 1 / 500
    cov = k * (1 + phi)
    assert np.allclose([cov[0, 0], cov[0, 1], cov[0, 13]], [8.0e-3, 6.080e-3, 4.001e-3], rtol=2e-4)
    w = (t >= 8) / 7
    errors = [
        math.sqrt(k * (1 + phi.sum() / 196)),
        math.sqrt(k * (c @ phi @ c)) / 227.5,
        math.sqrt(k * (1 + w @ phi @ w)),
    ]
    assert [f"{v:.4g}" for v in errors] == ["0.06937", "0.006281", "0.07379"]
    assert np.allclose(oc.analytic_cov(dp.DailyPanelConfig(**FULL["panel"])), cov, rtol=1e-12)


def test_u11_resume_and_cache_keys(record, tmp_path, monkeypatch):
    folder = tmp_path / "resumed"
    assert oc.run_grid(folder, SMALL, max_seconds=1e-9) == 3
    assert len(parts(folder)) == 1 and not (folder / "oc_meta.json").exists()
    assert oc.run_grid(folder, SMALL) == 0
    assert tables(folder) == tables(record)
    before = parts(folder)
    assert oc.run_grid(folder, SMALL, only="aa") == 0
    assert parts(folder) == before
    side = next((folder / "parts").glob(AA + ".json"))
    side.unlink()
    assert oc.run_grid(folder, SMALL, only="aa") == 0
    assert side.exists() and parts(folder) == before
    assert oc.run_grid(folder, dataclasses.replace(SMALL, replicates=5), only="aa") == 0
    assert len(parts(folder)) == len(before) + 1
    monkeypatch.setattr(oc, "code_fingerprint", lambda: "other")
    assert oc.run_grid(folder, SMALL, only="aa") == 0
    assert len(parts(folder)) == len(before) + 2


def test_u12_projection_above_the_ceiling_stops(tmp_path, capsys):
    design = dataclasses.replace(SMALL, wall_ceiling_seconds=0)
    assert oc.run_grid(tmp_path, design) == 4
    assert "case04: projected" in capsys.readouterr().out
    assert not list(tmp_path.rglob("*.*"))


def temp_root(tmp_path):
    folder = tmp_path / "case_studies" / FOLDER
    folder.mkdir(parents=True)
    (tmp_path / "pyproject.toml").write_text("[project]\nname = 'x'\n", encoding="utf-8")
    shutil.copy(CONFIG_PATH, folder / "config.yaml")
    return tmp_path


def test_u13_trial_runs(tmp_path):
    root = temp_root(tmp_path)
    assert oc.cmd_oc(root, replicates=2) == 2
    assert oc.cmd_oc(root, replicates=2, seed=805709341) == 2
    assert oc.cmd_oc(root, seed=805709341) == 2
    assert not (root / "data").exists() and not (root / "results").exists()
    assert oc.cmd_oc(root, replicates=2, seed=7, only="sweep_n20", jobs=1) == 0
    trial = root / "data" / "generated" / "case04_trial"
    assert (trial / "oc_meta.json").exists() and not (root / "results").exists()
    meta = json.loads((trial / "oc_meta.json").read_text("utf-8"))
    assert (meta["replicates"], meta["e_d_replicates"], meta["oc_seed"]) == (2, 2, 7)
    assert pd.read_csv(trial / "oc_scores.csv").empty


def test_u14_daily_files(record):
    contrasts = pd.read_csv(record / "oc_daily_contrasts.csv")
    assert len(contrasts) == min(SMALL.replicates, 20) * 14
    cov = pd.read_csv(record / "oc_daily_cov.csv")
    part = next((record / "parts").glob(AA + ".parquet"))
    rows = pd.read_parquet(part)
    rows = rows[(rows["estimator"] == "E-B") & (rows["estimand"] == "b0")]
    stored = rows[[f"d{t}" for t in range(1, 15)]].to_numpy()
    assert len(stored) == SMALL.replicates
    assert np.allclose(cov["empirical"], np.cov(stored, rowvar=False).ravel(), rtol=1e-9)
    assert np.allclose(contrasts["d"], stored.ravel(), rtol=1e-9)


def test_u15_pilot_and_run_through_the_command_line(tmp_path, monkeypatch, capsys):
    root = temp_root(tmp_path / "pilot")
    before = sorted(root.rglob("*"))
    monkeypatch.chdir(root)
    assert cli.main(["oc", "case04", "--pilot", "--jobs", "1"]) == 0
    out = capsys.readouterr().out
    assert "projected_s=" in out and "p_value" not in out
    assert sorted(root.rglob("*")) == before
    root = temp_root(tmp_path / "run")
    monkeypatch.chdir(root)
    assert cli.main(["run", "case04"]) == 0
    info = json.loads((root / "results/case04/run_cell.json").read_text("utf-8"))
    assert cli.main(["simulate", "case04"]) == 0
    manifest = json.loads((root / "data/manifests/case04.json").read_text("utf-8"))
    assert info["content_sha256"] == manifest["content_sha256"]["panel"]


def test_u16_columns_meta_and_public_text(record):
    for name, columns in oc.COLUMNS.items():
        assert list(pd.read_csv(record / name).columns) == columns.split()

    def refuse(token):
        raise AssertionError(f"not JSON: {token}")

    meta = json.loads((record / "oc_meta.json").read_text("utf-8"), parse_constant=refuse)
    keys = "case source case_seed oc_seed replicates e_d_replicates relabellings unit_ids "
    keys += "sweep_points jackknife_min_users code_sha256 library_versions abforensics_version "
    keys += "config_sha256 complete only tables units timing run"
    assert set(meta) == set(keys.split()) and meta["source"] == "simulated" and meta["complete"]
    spec = importlib.util.spec_from_file_location(
        "public_reader_check", ROOT / "scripts" / "public_reader_check.py"
    )
    check = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(check)
    for path in [*record.glob("oc_*"), *record.glob("parts/*.json")]:
        text = path.read_text(encoding="utf-8").casefold()
        assert not [p for p in check.PATTERNS if p.casefold() in text], path.name


def test_u18_only_one_unit_and_e_d_replicates(record, tmp_path):
    assert oc.run_grid(tmp_path, SMALL, only="aa") == 0
    meta = json.loads((tmp_path / "oc_meta.json").read_text("utf-8"))
    assert meta["complete"] is False and meta["only"] == "aa" and list(meta["units"]) == ["aa"]
    assert set(pd.read_csv(tmp_path / "oc_cells.csv")["unit"]) == {"aa"}
    assert oc.run_grid(tmp_path, SMALL, only="no_such_unit") == 2
    rows = pd.read_parquet(next((record / "parts").glob(AA + ".parquet")))
    assert sorted(rows.loc[rows["estimator"] == "E-D", "replicate"]) == [0, 1]


def one_directional(swap):
    """b1 cells of the interval estimators on panels with strong rising and falling effects."""
    names, rows, n = ("E-A", "E-B", "E-C"), [], 6
    truth = {"b0": 0.0, "b1": 0.0, "l8": 0.0}
    for r in range(n):
        sign = -1.0 if r >= 4 else 1.0
        delta = sign * dp.true_effect("linear", 6.0)
        frame = dp.simulate_daily_panel(units()["aa"].config, oc.panel_sequence(12, r), delta=delta)
        if swap:
            frame = frame.assign(a=1 - frame["a"])
        for row in oc.evaluate_frame(frame, truth, names, None, 0):
            rows.append(row | {"replicate": r})
    design = dataclasses.replace(SMALL, replicates=n)
    cells, _, _ = oc.summarise_unit(one_unit(names), pd.DataFrame(rows), truth, design)
    cell = pd.DataFrame(cells).set_index(["estimator", "estimand", "measure"])
    return {name: cell.xs((name, "b1"), level=("estimator", "estimand")) for name in names}


def test_up_and_down_rejections_add_to_the_two_sided_rate_and_swap_with_the_arms():
    straight, swapped = one_directional(False), one_directional(True)
    for name, cell in straight.items():
        up, down, both = (
            cell.loc[m, "value"] for m in ("rejection_up", "rejection_down", "rejection")
        )
        assert up > down > 0  # four of the six panels have a rising effect
        assert math.isclose(up + down, both)
        assert set(cell.loc[["rejection_up", "rejection_down"], "n_defined"]) == {
            cell.loc["rejection", "n_defined"]
        }
        assert swapped[name].loc["rejection_up", "value"] == down
        assert swapped[name].loc["rejection_down", "value"] == up


def test_only_b1_has_one_directional_rates(record):
    cells = pd.read_csv(record / "oc_cells.csv")
    got = cells[cells["measure"].isin(["rejection_up", "rejection_down"])]
    assert set(got["estimand"]) == {"b1"} and set(got["estimator"]) == {"E-A", "E-B", "E-C"}
    assert set(got["band_class"]) == {"no_band"} and got["nominal"].isna().all()


def test_baseline_ols_rejection_is_compared_with_its_analytic_value(record):
    cells = pd.read_csv(record / "oc_cells.csv")
    cells = cells[cells["measure"] == "rejection"]
    nominal = cells.set_index(["unit", "estimator", "estimand"])["nominal"]
    assert nominal["aa", "E-A", "b1"] == oc.R1
    assert nominal["aa", "E-A", "b0"] == oc.R0
    for where in (("aa", "E-A", "l8"), ("aa", "E-B", "b1"), ("aa", "E-B", "b0"),
                  ("aa", "E-C", "b1"), ("userweekday", "E-A", "b1")):  # fmt: skip
        assert nominal[where] == 0.05, where


def test_meta_counts_cached_and_computed_units(tmp_path):
    def counts():
        assert oc.run_grid(tmp_path, SMALL) == 0
        run = json.loads((tmp_path / "oc_meta.json").read_text("utf-8"))["run"]
        return run["cached_units"], run["computed_units"]

    n = len(oc.catalogue(SMALL))
    assert counts() == (0, n)
    assert counts() == (n, 0)


def test_undefined_and_failed_bucket_intervals_are_counted_and_left_out_of_rates():
    zero = {"b0": 0.0, "b1": 0.0, "l8": 0.0}
    unit = units()["aa"]
    panel = dp.simulate_daily_panel(unit.config, oc.panel_sequence(12, 0))
    cases = (
        ("nonfinite", [1] * 4 + [0] * 4, [0, 0, 0, 0, 1, 1, 2, 2]),  # one bucket holds an arm
        ("error", [1, 1, 0, 0] * 2, [0] * 4 + [1] * 4),  # two occupied buckets
        ("ok", [1, 0] * 4, [0, 0, 1, 1, 2, 2, 3, 3]),
    )
    rows = []
    for r, (status, a, bucket) in enumerate(cases):
        frame = panel.assign(a=np.repeat(a, 14), bucket=np.repeat(bucket, 14))
        got = oc.evaluate_frame(frame, zero, ("E-C",), None, 0)
        assert [row["estimand"] for row in got] == ["b0", "b1", "l8", "joint"]
        assert {row["status"] for row in got} == {status}
        rows += [row | {"replicate": r} for row in got]
    design = dataclasses.replace(SMALL, replicates=len(cases))
    cells, counts, _ = oc.summarise_unit(one_unit(("E-C",)), pd.DataFrame(rows), zero, design)
    for count in counts:
        got = tuple(count[k] for k in ("attempted", "defined", "nonfinite", "error", "failed"))
        assert got == (3, 1, 1, 1, 2), count["estimand"]
    assert {cell["n_defined"] for cell in cells} == {1}


def test_pre_registered_band_edges():
    names = ["aa", "aa_phi_-0.3", "aa_phi_0.0", "aa_phi_0.3", "aa_phi_0.7"]
    names += ["aa_amp_1.0", "userweekday"]
    bands = {
        row[:5]: tuple(None if v is None else round(v, 6) for v in row[5:7])
        for row in oc._bands(5000, 3000, names)
    }
    exact = (0.038063, 0.061937)
    assert bands["P2a", "aa", "E-A", "b1", "rejection"] == (0.223123, 0.259427)
    assert bands["P2b", "aa", "E-A", "b0", "rejection"] == (0.638473, 0.678709)
    assert [k[1] for k in bands if k[0] == "P4"] == names
    assert {v for k, v in bands.items() if k[0] == "P4"} == {exact}
    assert bands["P5", "effect_constant_s0.2", "E-D", "none", "rejection"] == exact
    assert bands["P6", "effect_ushape_s0.2", "E-D", "none", "rejection"] == (0.061937, None)
    assert [v for k, v in bands.items() if k[0] == "P3"] == [(0.93, 0.97)] * 4


def test_sweeps_flag_is_refused_for_case04(tmp_path, monkeypatch):
    root = temp_root(tmp_path)
    monkeypatch.chdir(root)
    assert cli.main(["oc", "case04", "--sweeps"]) == 2
    assert not (root / "results").exists()
