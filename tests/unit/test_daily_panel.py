"""Tests of the simulated daily panel generator and its commands. All data are simulated."""

import hashlib
import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from abforensics import cli
from abforensics.simulation import daily_panel as dp

ROOT = Path(__file__).resolve().parents[2]
FOLDER = "04_effect_that_changed_every_day"
CONFIG = dp.DailyPanelConfig(
    users=12,
    sigma_u2=1.0,
    sigma_e2=1.5,
    phi=0.52,
    weekly_amplitude=0.5,
    buckets=5,
    sigma_h2=0.3,
    tau2=0.4,
)


def loop_panel(cfg, seed, delta):
    n = cfg.users
    streams = [np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(5)]
    a = streams[0].permutation(np.array([1] * (n // 2) + [0] * (n // 2)))
    alpha = np.sqrt(cfg.sigma_u2) * streams[1].standard_normal(n)
    z = streams[2].standard_normal((n, 14))
    h = np.sqrt(cfg.sigma_h2) * streams[3].standard_normal((2, 14))
    u = np.sqrt(cfg.tau2) * streams[4].standard_normal((n, 7))
    rows = []
    for i in range(n):
        digest = hashlib.sha256(str(i).encode("ascii")).digest()
        e = 0.0
        for t in range(1, 15):
            scale = cfg.sigma_e2 if t == 1 else cfg.sigma_e2 * (1 - cfg.phi**2)
            e = (0.0 if t == 1 else cfg.phi * e) + np.sqrt(scale) * z[i, t - 1]
            y = (
                alpha[i]
                + cfg.weekly_amplitude * np.sin(2 * np.pi * t / 7)
                + a[i] * delta[t - 1]
                + h[a[i], t - 1]
                + u[i, t % 7]
                + e
            )
            rows.append((i, int.from_bytes(digest[:8], "big") % cfg.buckets, t, a[i], y))
    return pd.DataFrame(rows, columns=["user_id", "bucket", "day", "a", "y"])


def same(got, want):
    assert list(got.columns) == list(want.columns)
    assert np.allclose(got.to_numpy(float), want.to_numpy(float), rtol=1e-9, atol=1e-12)


def daily_effects(frame):
    means = frame.groupby(["day", "a"])["y"].mean().unstack("a")
    return (means[1] - means[0]).to_numpy()


def test_t14_generator_matches_loop():
    delta = np.linspace(-1, 1, 14)
    got = dp.simulate_daily_panel(CONFIG, 141, delta=delta)
    same(got, loop_panel(CONFIG, 141, delta))


def test_t14_reproducible_and_balanced():
    first = dp.simulate_daily_panel(CONFIG, 142)
    pd.testing.assert_frame_equal(first, dp.simulate_daily_panel(CONFIG, 142))
    sequence = np.random.SeedSequence(142)
    for _ in range(2):
        pd.testing.assert_frame_equal(first, dp.simulate_daily_panel(CONFIG, sequence))
    assert first.groupby("user_id")["a"].first().sum() == CONFIG.users // 2


def test_t14_scenario_terms():
    base = dp.simulate_daily_panel(CONFIG, 143)
    fields = {**CONFIG.__dict__}
    flat = dp.simulate_daily_panel(dp.DailyPanelConfig(**{**fields, "weekly_amplitude": 0.0}), 143)
    assert np.allclose(daily_effects(base), daily_effects(flat), rtol=0, atol=1e-12)
    delta = np.arange(14.0)
    lifted = dp.simulate_daily_panel(CONFIG, 143, delta=delta)
    assert np.allclose(lifted["y"] - base["y"], base["a"] * delta[base["day"] - 1], atol=1e-12)
    calm = dp.simulate_daily_panel(dp.DailyPanelConfig(**{**fields, "sigma_h2": 0.0}), 143)
    shift = (base["y"] - calm["y"]).groupby([base["a"], base["day"]])
    assert (shift.max() - shift.min()).max() < 1e-12
    assert shift.mean().abs().min() > 0


@pytest.mark.parametrize(
    "bad",
    [
        {"users": 5},
        {"users": 2},
        {"sigma_u2": -1.0},
        {"sigma_e2": float("nan")},
        {"sigma_h2": -0.1},
        {"tau2": -0.1},
        {"phi": 1.0},
        {"buckets": 0},
    ],
)
def test_t13_invalid_config_raises(bad):
    with pytest.raises(ValueError):
        dp.DailyPanelConfig(**{**CONFIG.__dict__, **bad})


def curve(shape, t):
    s = (t - 1) / 13
    c = t - 7.5
    return {
        "null": 0 * t,
        "linear": s,
        "concave2": s ** (1 / 2),
        "concave3": s ** (1 / 3),
        "changepoint": (t >= 8).astype(float),
        "decay": np.exp(-(t - 1) / 3),
        "weekday": np.sin(2 * np.pi * t / 7),
        "constant": np.ones_like(c),
        "ushape": (c**2 - 227.5 / 14) / 42,
    }[shape]


def check_truths(manifest):
    t = np.arange(1.0, 15.0)
    x = np.column_stack([np.ones(14), t - 7.5])
    sizes = {"null": 0.0, "constant": 0.2, "ushape": 0.2}
    names = [
        "null",
        "linear",
        "concave2",
        "concave3",
        "changepoint",
        "decay",
        "weekday",
        "constant",
        "ushape",
    ]
    assert list(manifest["truths"]) == names
    for shape, truth in manifest["truths"].items():
        size = sizes.get(shape, 1.0)
        delta = size * curve(shape, t)
        b0, b1 = np.linalg.lstsq(x, delta, rcond=None)[0]
        assert truth["size"] == size
        for key, value in zip(("b0", "b1", "l8"), (b0, b1, delta[7:].mean()), strict=True):
            if abs(value) < 1e-12:
                assert truth[key] == 0.0, (shape, key)
        got = [truth["b0"], truth["b1"], truth["l8"]]
        assert np.allclose(got, [b0, b1, delta[7:].mean()], rtol=1e-6, atol=1e-12)


def test_t17_simulate_writes_manifest(tmp_path):
    folder = tmp_path / "case_studies" / FOLDER
    folder.mkdir(parents=True)
    shutil.copy(ROOT / "case_studies" / FOLDER / "config.yaml", folder / "config.yaml")
    assert cli.cmd_simulate(tmp_path, "case04", None) == 0
    raw = (tmp_path / "data" / "manifests" / "case04.json").read_bytes()
    assert b"\r" not in raw
    manifest = json.loads(raw)
    check_truths(manifest)
    frame = pd.read_parquet(tmp_path / "data" / "generated" / "case04" / "panel.parquet")
    assert manifest["row_counts"] == {"panel": len(frame)} == {"panel": 14000}
    assert manifest["arm_counts"] == {"control": 500, "treated": 500}
    assert manifest["seed"] == 4112286184 and manifest["source"] == "simulated"
    assert manifest["shape"] == "null"


def test_t17_committed_manifest_truths():
    path = ROOT / "data" / "manifests" / "case04.json"
    check_truths(json.loads(path.read_text(encoding="utf-8")))


@pytest.mark.parametrize("command", ["run", "oc"])
def test_t18_unbuilt_commands_refuse(command, capsys):
    assert cli.main([command, "case04"]) == 2
    assert f"abf {command} case04 is not built yet" in capsys.readouterr().err
