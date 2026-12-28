"""Tests for the Case 03 operating-characteristic harness (src/abforensics/simulation/oc_case03.py).

Every expected value comes from outside the harness: a figure of the Case 03 design specification,
a count computed by hand, or a plain loop over the time_block functions written in this file.
"""

import dataclasses
import hashlib
import json
import math
import re
import shutil
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
import yaml
from scipy import stats

from abforensics.cli import CASES, main
from abforensics.inference import time_block as tb
from abforensics.inference.means import difference_in_means
from abforensics.simulation import oc_case03 as oc
from abforensics.simulation import surrogate_case03 as sc
from abforensics.simulation import switchback_load as sl

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "case_studies" / oc.CASE_FOLDER / "config.yaml"
TINY = oc.Grid((2, 6), (1, 4), (0, 1, 4), (0.02,), (0.5,), (4, 0.02, 0.5))
SETTINGS = oc.Settings(replicates=3, exact_replicates=2, resamples=19, min_qualifying=2)
LENGTHS = (1, 2, 4, 6, 12, 24)
Z = 1.959964


def tiny_series(seed):
    load = np.exp(np.random.default_rng(seed).normal(10.0, 0.2, 240))
    baseline = np.random.default_rng(seed + 1).normal(0.0, 0.1, 240)
    return oc.Series("tiny", load, baseline, "main", 4242, "test")


def keys_of(grid, length, *, cell=None, exact=True):
    keys = oc.catalogue(grid, length, effect=True, exact=exact)
    return [k for k in keys if cell is None or k.cell == cell]


def test_catalogue_counts():
    aa = [len(keys_of(oc.FROZEN_GRID, n, cell="aa")) for n in LENGTHS]
    effect = [len(keys_of(oc.FROZEN_GRID, n, cell="effect")) for n in LENGTHS]
    plain = [len(keys_of(oc.FROZEN_GRID, n, cell="aa", exact=False)) for n in LENGTHS]
    exact = [sum(k.method == "exact" for k in keys_of(oc.FROZEN_GRID, n)) for n in LENGTHS]
    assert aa == [54, 72, 90, 98, 98, 98]
    assert effect == [596, 920, 1246, 1462, 1462, 1462]
    assert plain == [46, 64, 82, 90, 90, 90]
    assert exact == [10, 10, 12, 12, 12, 12]
    for n in LENGTHS:
        keys = keys_of(oc.FROZEN_GRID, n)
        assert len(set(keys)) == len(keys)
        assert keys[0] == ("aa", 0, 0, 0.0, 0.0, "adjusted", "E-A", "iid_welch")
    every = [(n, k) for n in LENGTHS for k in keys_of(oc.FROZEN_GRID, n, cell="effect")]
    adjusted = [(n, k) for n, k in every if k.outcome == "adjusted"]
    assert sum(k.estimator == "E-E-period" and k.method == "bound" for _, k in adjusted) == 135
    assert (
        sum(k.estimator == "JOINT" and k.method == "primary" and n >= 6 for n, k in adjusted) == 81
    )
    rule = [
        k.method == "jackknife" and k.w == k.k and k.k < n
        for n, k in adjusted
        if k.estimator == "E-B"
    ]
    assert sum(rule) == 108
    assert [len(keys_of(TINY, 2, cell=c)) for c in ("aa", "effect")] == [52, 66]
    assert [len(keys_of(TINY, 6, cell=c)) for c in ("aa", "effect")] == [70, 96]


def test_config_matches_the_frozen_design():
    config = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
    assert oc.load_design(config) == (oc.FROZEN_GRID, oc.Settings())
    assert oc.CASE_FOLDER == CASES["case03"]
    for edit in (
        lambda c: c["grid"].update(L=[1, 2, 4, 6, 12]),
        lambda c: c["seeds"].update(oc=1),
        lambda c: c["design"].update(floor_relative=0.01),
        lambda c: c["operating_characteristics"].update(resamples=99),
    ):
        copy = yaml.safe_load(CONFIG.read_text(encoding="utf-8"))
        edit(copy)
        with pytest.raises(ValueError, match="config key"):
            oc.load_design(copy)


def test_truth_table():
    table = oc.truth_table(np.ones(8760), oc.FROZEN_GRID, LENGTHS)
    assert len(table) == 2376
    g = table[table.estimator == "E-G"]
    for delta, expected in ((0.01, -0.01005033585), (0.02, -0.02020270732), (0.05, -0.05129329439)):
        assert np.allclose(g[g.delta == delta].truth, expected, atol=1e-10)
    flat = table[(table.delta == 0.02) & (table.rho == 0.5) & ~table.estimator.isin(["E-G", "E-H"])]
    assert np.allclose(flat.truth, -0.01005033585, atol=1e-10)
    one = table[(table.rho == 1.0) & ~table.estimator.isin(["E-G", "E-H"])]
    assert np.allclose(one.truth, 0.0, atol=1e-12)
    h = table[
        (table.estimator == "E-H") & (table.k == 4) & (table.delta == 0.02) & (table.rho == 0.5)
    ]
    assert len(h) == 4 and np.allclose(h.truth, 0.0043176, atol=1e-7)
    assert np.allclose(table.gap, 0.0, atol=1e-12)
    series = tiny_series(41)
    tiny = oc.truth_table(series.load, TINY, (2, 6))
    assert len(tiny) == 52
    for row in tiny.itertuples():
        layout = sl.epoch_layout(240, row.L)
        direct = sl.estimator_truths(
            series.load, layout, k=row.k, w=row.w, delta=row.delta, rho=row.rho
        )
        assert abs(row.truth - direct[row.estimator]) < 1e-12


def test_replicate_seeds():
    for length, rep, treated in ((24, 0, 182), (24, 1, 183), (6, 0, 753), (1, 1, 4443)):
        draw = oc.replicate_assignment(8760, length, sl.OC_SEED, rep)
        ss = np.random.SeedSequence(2959726433, spawn_key=(length, rep))
        coins = np.random.default_rng(ss).random(draw.layout.n_epochs) < 0.5
        assert (draw.coins == coins).all() and int(draw.coins.sum()) == treated
    ss = oc.exact_sequence(2959726433, 24, 0)
    assert ss.spawn_key == (24, 0, 1)
    assert int((np.random.default_rng(ss).random((999, 363)) < 0.5).sum()) == 181694


def plain_results(series, length, rep, settings):
    """Every key of the unit on one draw, written out against the time_block functions."""
    asg = sl.epoch_assign(240, length, np.random.SeedSequence(sl.OC_SEED, spawn_key=(length, rep)))
    a, ids, pos = asg.a, asg.layout.epoch_id, asg.layout.epoch_position
    out = {}
    for key in oc.catalogue(TINY, length, effect=True, exact=True):
        if key.estimator == "JOINT":
            continue
        x = series.load
        if key.cell == "effect":
            x = sl.apply_intervention(x, a, delta=key.delta, rho=key.rho, k=key.k)
        y = np.log(x) - series.baseline if key.outcome == "adjusted" else np.log(x)
        e, m = key.estimator, key.method
        if e == "E-A":
            d = difference_in_means(
                y[a == 1], y[a == 0], estimand="tau_p", analysis_unit="hour", lift=False
            )
            est, se = d.absolute_difference, d.standard_error
            res = SimpleNamespace(
                estimate=est,
                lower=est - Z * se,
                upper=est + Z * se,
                reject=abs(est) > Z * se,
                status="ok",
            )
        elif e in ("E-B", "E-C"):
            res = tb.epoch_difference(y, a, ids, pos, washout=key.w, variance=m)
        elif e == "E-D":
            res = tb.hac_difference(
                y, a, pos, bandwidth=length if m == "hac_L" else 2 * length, washout=key.w
            )
        elif e in ("E-F", "E-G", "E-H"):
            contrast = {"E-F": "hajek", "E-G": "switch_on", "E-H": "exit"}[e]
            res = tb.exposure_contrast(y, a, ids, pos, k=key.k, contrast=contrast, variance=m)
        else:
            resolution = "period" if e == "E-E-period" else "hour"
            res = tb.lag_p_effect(y, a, ids, k=key.k or 1, resolution=resolution, L=length)
            if m == "exact" and rep < settings.exact_replicates:
                ss = np.random.SeedSequence(sl.OC_SEED, spawn_key=(length, rep, 1))
                p, _ = tb.ht_exact_test(
                    y,
                    ids,
                    k=key.k or 1,
                    resolution=resolution,
                    L=length,
                    observed_abs=abs(res.estimate),
                    seed_sequence=ss,
                    R=settings.resamples,
                )
                res = SimpleNamespace(
                    estimate=res.estimate, lower=None, upper=None, reject=p <= 0.05, status="ok"
                )
            elif m == "exact":
                continue
        out[key] = res
    return out


def test_harness_matches_a_plain_loop():
    series = tiny_series(41)
    for length in (2, 6):
        ctx = oc.make_context(series, length, TINY, SETTINGS, sl.OC_SEED)
        arrays = oc.run_unit(ctx, 3, jobs=1)
        for rep in range(3):
            plain = plain_results(series, length, rep, SETTINGS)
            for i, key in enumerate(ctx.keys):
                if key.estimator == "JOINT":
                    g, h = (plain[p] for p in ctx.parents[i])
                    rect = tb.bonferroni_rectangle(g, h)
                    pair = (0.0, 0.0)
                    if key.cell == "effect":
                        both = sl.estimator_truths(
                            series.load,
                            sl.epoch_layout(len(series.load), length),
                            k=key.k,
                            w=key.w,
                            delta=key.delta,
                            rho=key.rho,
                        )
                        pair = (both["E-G"], both["E-H"])
                    assert np.allclose(ctx.joint_truth[i], pair, atol=1e-12, rtol=0)
                    expected = tb.rectangle_covers(rect, *pair)
                    assert arrays["covers"][rep, i] == expected
                    continue
                if key not in plain:
                    assert arrays["reject"][rep, i] == -1 and rep >= 2 and key.method == "exact"
                    continue
                res, truth = plain[key], 0.0
                if key.cell == "effect":
                    direct = sl.estimator_truths(
                        series.load,
                        sl.epoch_layout(240, length),
                        k=key.k,
                        w=key.w,
                        delta=key.delta,
                        rho=key.rho,
                    )
                    truth = direct[key.estimator]
                assert abs(ctx.truth[i] - truth) < 1e-12
                est = arrays["estimate"][rep, i]
                assert (math.isnan(est) and res.estimate is None) or abs(est - res.estimate) < 1e-12
                if res.lower is None:
                    assert arrays["covers"][rep, i] == -1 and math.isnan(
                        arrays["half_width"][rep, i]
                    )
                else:
                    assert abs(arrays["half_width"][rep, i] - (res.upper - res.estimate)) < 1e-12
                    assert arrays["covers"][rep, i] == (res.lower <= truth <= res.upper)
                assert arrays["reject"][rep, i] == (-1 if res.reject is None else int(res.reject))
                assert arrays["status"][rep, i] == oc.STATUS_CODES[res.status]
                shipped = key.estimator == "E-B" and key.method == "jackknife"
                code = {"ship": 1, "hold": 2, "continue": 3}  # written here, not read from oc
                want = 0
                if shipped and res.lower is not None:
                    want = code[tb.ship_rule(res.lower, res.upper)]
                assert arrays["branch"][rep, i] == want
                counts = getattr(res, "n_qualifying", None) or (-1, -1)
                assert (arrays["nq_first"][rep, i], arrays["nq_second"][rep, i]) == tuple(counts)
        if length == 6:
            by = {k: i for i, k in enumerate(ctx.keys)}
            w0 = by[("effect", 1, 0, 0.02, 0.5, "adjusted", "E-B", "jackknife")]
            w1 = by[("effect", 1, 1, 0.02, 0.5, "adjusted", "E-B", "jackknife")]
            assert (np.abs(arrays["estimate"][:, w0] - arrays["estimate"][:, w1]) > 1e-9).any()
            adj = by[("effect", 4, 0, 0.02, 0.5, "adjusted", "E-G", "welch")]
            raw = by[("effect", 4, 0, 0.02, 0.5, "unadjusted", "E-G", "welch")]
            assert (np.abs(arrays["estimate"][:, adj] - arrays["estimate"][:, raw]) > 1e-9).any()
    ctx = oc.make_context(series, 6, TINY, SETTINGS, sl.OC_SEED)
    serial = oc.run_unit(ctx, 6, jobs=1)
    with ProcessPoolExecutor(max_workers=2) as pool:
        parallel = oc.run_unit(ctx, 6, jobs=2, executor=pool)
    assert all(np.array_equal(serial[f], parallel[f], equal_nan=True) for f in oc.FIELDS)


def hand_context(keys, truth, settings):
    base = oc.make_context(tiny_series(41), 6, TINY, settings, sl.OC_SEED)
    return base._replace(
        keys=tuple(keys), truth=np.array(truth, dtype=float), parents={}, joint_truth={}
    )


def hand_arrays(n_draws, extra=0):
    covers, reject = np.ones((n_draws, 1), np.int8), np.zeros((n_draws, 1), np.int8)
    covers[13:16], reject[10:13] = 0, 1
    first = np.full((n_draws, 1), 30, np.int32)
    first[:10] = 29
    status = np.zeros((n_draws, 1), np.int8)
    status[n_draws - extra :] = 2
    return {
        "estimate": np.full((n_draws, 1), 1.1), "half_width": np.full((n_draws, 1), 0.2),
        "covers": covers, "reject": reject, "status": status,
        "branch": np.zeros((n_draws, 1), np.int8), "nq_first": first,
        "nq_second": np.full((n_draws, 1), 40, np.int32),
    }  # fmt: skip


def test_joint_and_summary_by_hand():
    parent = SimpleNamespace(estimate=0.0, variance=1.0)
    assert oc.joint_covers(parent, parent, 2.1, 0.0) is True  # 1.959964 < 2.1 < 2.241403
    assert oc.joint_covers(parent, parent, 2.3, 0.0) is False
    key = oc.Key("effect", 1, 0, 0.02, 0.5, "adjusted", "E-F", "welch")
    settings = dataclasses.replace(SETTINGS, min_qualifying=30)
    row = oc.summarise(hand_context([key], [1.0], settings), hand_arrays(40)).iloc[0]
    assert (row.B, row.n_used, row.n_below_min) == (40, 30, 10) and row.excluded_share == 0.25
    assert row.rejection == 0.1 and abs(row.rejection_mc_se - 0.05477225575) < 1e-9
    assert abs(row.coverage - 0.9) < 1e-12 and abs(row.bias - 0.1) < 1e-12
    assert not pd.isna(row.flag_coverage) and not row.flag_coverage
    assert not pd.isna(row.flag_bias) and row.flag_bias
    row = oc.summarise(hand_context([key], [1.0], settings), hand_arrays(42, extra=2)).iloc[0]
    assert (row.B, row.n_used, row.n_no_variance) == (42, 30, 2)
    grid = oc.Grid((6,), (4,), (0, 1), (0.02,), (0.0, 0.5, 1.0), (4, 0.02, 0.5))
    ctx = oc.make_context(tiny_series(41), 6, grid, SETTINGS, sl.OC_SEED)
    table = oc.summarise(ctx, oc.run_unit(ctx, 3, jobs=1, exact=False))
    h = table[(table.estimator == "E-H") & (table.method == "welch")]
    kinds = {rho: set(h[h.rho == rho].rejection_kind) for rho in (0.0, 0.5)}
    assert kinds == {0.0: {"type_i"}, 0.5: {"power"}}
    one = table[(table.rho == 1.0) & (table.estimand == "tau_p")]
    assert len(one) > 0 and (one.truth != 0.0).all() and (one.rejection_kind == "power").all()
    kg, kh = (oc.Key("effect", 4, 0, 0.02, 0.5, "adjusted", e, "welch") for e in ("E-G", "E-H"))
    joint = oc.Key("effect", 4, 0, 0.02, 0.5, "adjusted", "JOINT", "primary")
    ctx = hand_context([kg, kh, joint], [1.0, 1.0, 1.0], settings)._replace(parents={2: (kg, kh)})
    arrays = {name: np.tile(a, (1, 3)) for name, a in hand_arrays(40).items()}
    arrays["nq_first"][:] = 30
    arrays["nq_first"][:, 2] = arrays["nq_second"][:, 2] = -1
    arrays["nq_second"][:5, 1] = 29  # the E-H parent is below the minimum on 5 of 40 draws
    used = oc.summarise(ctx, arrays).n_used.tolist()
    assert used == [40, 35, 35]
    assert oc.summarise(ctx, arrays).n_below_min.tolist() == [0, 5, 5]


def test_flags_use_the_nominal_se():
    key = oc.Key("aa", 1, 0, 0.0, 0.0, "adjusted", "E-F", "welch")
    settings = dataclasses.replace(SETTINGS, min_qualifying=30)
    for hits, size, flagged in (
        (4, 200, False),
        (0, 200, True),
        (130, 2000, True),
        (10, 200, False),
    ):
        arrays = hand_arrays(size)
        arrays["covers"][:], arrays["reject"][:] = 1, 0
        arrays["reject"][:hits] = 1
        arrays["nq_first"][:] = 40
        row = oc.summarise(hand_context([key], [0.0], settings), arrays).iloc[0]
        assert row.rejection_kind == "type_i" and row.n_used == size
        assert bool(row.flag_rejection) is flagged
        assert abs(row.rejection_p_exact - stats.binomtest(hits, size, 0.05).pvalue) < 1e-12
        assert abs(row.coverage_p_exact - stats.binomtest(size, size, 0.95).pvalue) < 1e-12
        assert row.flag_coverage
        observed = math.sqrt(hits / size * (1 - hits / size) / size)
        assert abs(row.rejection_mc_se - observed) < 1e-12
    assert abs(stats.binomtest(4, 200, 0.05).pvalue - 0.050246259756292586) < 1e-12
    assert abs(stats.binomtest(200, 200, 0.95).pvalue - 6.112019754774124e-05) < 1e-12
    effect = oc.Key("effect", 1, 0, 0.02, 0.5, "adjusted", "E-F", "welch")
    row = oc.summarise(hand_context([effect], [0.5], settings), hand_arrays(200)).iloc[0]
    assert row.rejection_kind == "power"
    assert pd.isna(row.flag_rejection) and pd.isna(row.rejection_p_exact)
    # coverage flag: 196 of 200 cover, 0.98 is 0.03 from 0.95; 3 SE is
    # 0.0462331 nominal (no flag) and 0.0296985 observed (a flag)
    arrays = hand_arrays(200)
    arrays["covers"][:], arrays["reject"][:] = 1, 0
    arrays["covers"][:4] = 0
    arrays["reject"][:10] = 1
    arrays["nq_first"][:] = 40
    row = oc.summarise(hand_context([key], [0.0], settings), arrays).iloc[0]
    assert row.n_used == 200 and abs(row.coverage - 0.98) < 1e-12
    assert bool(row.flag_coverage) is False
    assert abs(row.coverage_p_exact - stats.binomtest(196, 200, 0.95).pvalue) < 1e-12
    # n is the rate's own denominator, not B: 2,000 scheduled, 1,800 below
    # the minimum, 4 rejections in 200 used; 3 SE 0.0462331 at 200, 0.0146202 at 2,000
    arrays = hand_arrays(2000)
    arrays["covers"][:], arrays["reject"][:] = 1, 0
    arrays["nq_first"][:] = 40
    arrays["nq_first"][:1800] = 29
    arrays["reject"][1800:1804] = 1
    row = oc.summarise(hand_context([key], [0.0], settings), arrays).iloc[0]
    assert (row.B, row.n_used, row.n_below_min) == (2000, 200, 1800)
    assert abs(row.rejection - 0.02) < 1e-12
    assert bool(row.flag_rejection) is False
    assert abs(row.rejection_p_exact - stats.binomtest(4, 200, 0.05).pvalue) < 1e-12


def test_add_bh():
    first = pd.DataFrame(
        {"coverage_p_exact": [0.01, 0.03, np.nan], "rejection_p_exact": [0.02, 0.04, np.nan]}
    )
    out = oc.add_bh(first)  # one family of four: every q is 0.04 by hand
    assert np.allclose(out.coverage_q_bh, [0.04, 0.04, np.nan], atol=1e-12, equal_nan=True)
    assert np.allclose(out.rejection_q_bh, [0.04, 0.04, np.nan], atol=1e-12, equal_nan=True)
    second = pd.DataFrame({"coverage_p_exact": [0.001, np.nan], "rejection_p_exact": [0.5, np.nan]})
    out = oc.add_bh(second)  # q = min(0.001 * 2 / 1, 0.5 * 2 / 2) from the top
    assert np.allclose(out.coverage_q_bh, [0.002, np.nan], atol=1e-12, equal_nan=True)
    assert np.allclose(out.rejection_q_bh, [0.5, np.nan], atol=1e-12, equal_nan=True)


def test_exact_rows_and_rule_column():
    ctx = oc.make_context(tiny_series(41), 6, TINY, SETTINGS, sl.OC_SEED)
    table = oc.summarise(ctx, oc.run_unit(ctx, 3, jobs=1))
    exact = table[table.method == "exact"]
    assert len(exact) > 0
    assert (exact.B == 2).all() and (exact.n_used == 2).all() and (exact.excluded_share == 0).all()
    assert (table[table.method != "exact"].B == 3).all()
    expected = (
        (table.estimator == "E-B")
        & (table.method == "jackknife")
        & (table.cell == "effect")
        & (table.w == table.k)
        & (table.k < table.L)
    )
    assert (table.rule_registered == expected).all() and expected.any()
    assert (table.rule_registered & (table.w != table.k)).sum() == 0
    assert ((table.w != table.k) & (table.k < table.L) & (table.estimator == "E-B")).any()


def test_flat_series_biases():
    flat = oc.Series("flat", np.ones(480), np.zeros(480), "main", 1, "test")
    grid = oc.Grid((6,), (4,), (0, 4), (0.02,), (0.5,), (4, 0.02, 0.5))
    settings = oc.Settings(replicates=200, exact_replicates=0, resamples=19, min_qualifying=2)
    ctx = oc.make_context(flat, 6, grid, settings, sl.OC_SEED)
    table = oc.summarise(ctx, oc.run_unit(ctx, 200, jobs=1)).set_index(
        ["cell", "outcome", "estimator", "method", "w"]
    )

    def bias(est, method, w):
        return table.loc[("effect", "adjusted", est, method, w)].bias

    for est, method, w in (
        ("E-B", "jackknife", 4),
        ("E-D", "hac_L", 4),
        ("E-F", "welch", 0),
        ("E-G", "welch", 0),
        ("E-H", "welch", 0),
    ):
        assert abs(bias(est, method, w)) < 1e-10
    row = table.loc[("effect", "adjusted", "E-B", "jackknife", 0)]
    assert 0.20 < row.bias / row.truth < 0.40
    adjusted, raw = (table.xs(o, level="outcome") for o in ("adjusted", "unadjusted"))
    assert np.allclose(adjusted.bias.fillna(0), raw.bias.fillna(0), atol=1e-12)


def csv_bytes(folder):
    return {
        n: (folder / n).read_bytes()
        for n in ("oc_truths.csv", "oc_aa.csv", "oc_effect.csv", "oc_robustness.csv")
    }


def test_cache_resume_and_max_seconds(tmp_path, capsys):
    series = [tiny_series(41)]
    first, second = tmp_path / "resumed", tmp_path / "uninterrupted"
    kwargs = {"only": None, "jobs": 1}
    assert oc.run_grid(first, series, TINY, SETTINGS, max_seconds=1e-9, **kwargs) == 3
    assert len(list((first / "parts").glob("*.parquet"))) == 1
    assert len(list((first / "parts").glob("*.json"))) == 1
    assert oc.run_grid(first, series, TINY, SETTINGS, max_seconds=1e-9, **kwargs) == 0
    capsys.readouterr()
    assert oc.run_grid(first, series, TINY, SETTINGS, **kwargs) == 0
    assert capsys.readouterr().out.count("cached") == 2
    assert oc.run_grid(second, series, TINY, SETTINGS, only=None, jobs=2) == 0
    assert csv_bytes(first) == csv_bytes(second)
    assert len((second / "oc_aa.csv").read_text().splitlines()) == 123
    bigger = dataclasses.replace(SETTINGS, replicates=4)
    assert oc.run_grid(first, series, TINY, bigger, **kwargs) == 0
    assert len(list((first / "parts").glob("*.parquet"))) == 4


def significant_digits(field):
    digits = re.sub(r"[eE][+-]?\d+$", "", field).replace("-", "").replace(".", "").lstrip("0")
    return len(digits)


def test_bytes(tmp_path):
    series = [tiny_series(41)]
    for name in ("one", "two"):
        assert oc.run_grid(tmp_path / name, series, TINY, SETTINGS, only="L6", jobs=1) == 0
    for path in (tmp_path / "one").glob("oc_*"):
        raw = path.read_bytes()
        assert b"\r" not in raw and raw.endswith(b"\n")
    for path in (tmp_path / "one").glob("*.csv"):
        for line in path.read_text().splitlines()[1:]:
            fields = [f for f in line.split(",") if re.fullmatch(r"-?\d+\.\d+(e[+-]?\d+)?", f)]
            assert all(significant_digits(f) <= 10 for f in fields)
    meta = [json.loads((tmp_path / n / "oc_meta.json").read_text()) for n in ("one", "two")]
    assert all(m.pop("run")["jobs"] == 1 for m in meta) and meta[0] == meta[1]
    assert meta[0]["complete"] is False and meta[0]["tables"]["oc_aa.csv"] == 70


@pytest.fixture
def root(tmp_path):
    for rel in (f"case_studies/{oc.CASE_FOLDER}/config.yaml", sc.PARAMS_RELPATH.as_posix()):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / rel, tmp_path / rel)
    return tmp_path


def write_slices(root, other_source=None):
    params = sc.load_params(ROOT / sc.PARAMS_RELPATH)
    tracked = json.loads((ROOT / "data/manifests/case03.json").read_text(encoding="utf-8"))
    (root / "data/manifests").mkdir(parents=True, exist_ok=True)
    (root / "data/raw/opsd").mkdir(parents=True, exist_ok=True)
    for year in (2016, 2017, 2018, 2019):
        rows = 8784 if year == 2016 else 8760
        frame = sc.simulate_load(params, seed=year, start=f"{year}-01-01T00:00:00Z", hours=rows)
        out = pd.DataFrame({"utc_timestamp": frame.utc_timestamp, sc.LOAD_COLUMN: frame.load})
        path = root / f"data/raw/opsd/opsd_de_load_{year}.csv"
        out.to_csv(path, index=False, lineterminator="\n", float_format="%.10g")
        info = dict(tracked, year=year, row_count=rows)
        info["slice_sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
        if year == 2017 and other_source:
            info["source_sha256"] = other_source
        name = "case03.json" if year == 2018 else f"case03_{year}.json"
        (root / "data/manifests" / name).write_text(json.dumps(info), encoding="utf-8")


def lines(path):
    return len(path.read_text(encoding="utf-8").splitlines())


def test_cmd_oc_paths(root, capsys):
    assert oc.cmd_oc(root, replicates=2, jobs=1) == 2
    assert "scripts/fetch_opsd.py" in capsys.readouterr().err and not (root / "results").exists()
    assert oc.cmd_oc(root, replicates=2, seed=1, jobs=1) == 2
    err = capsys.readouterr().err
    assert "2959726433" in err and "fetch_opsd.py" not in err and not (root / "results").exists()
    assert oc.cmd_oc(root, replicates=2, synthetic=True, only="L24", jobs=1) == 0
    out = root / "data/generated/case03_synthetic/oc"
    counts = {
        n: lines(out / n)
        for n in ("oc_aa.csv", "oc_effect.csv", "oc_truths.csv", "oc_robustness.csv")
    }
    assert counts == {
        "oc_aa.csv": 99,
        "oc_effect.csv": 1463,
        "oc_truths.csv": 487,
        "oc_robustness.csv": 1,
    }
    assert not (root / "results").exists()
    meta = json.loads((out / "oc_meta.json").read_text(encoding="utf-8"))
    for name in ("oc_aa.csv", "oc_effect.csv", "oc_robustness.csv"):
        table = pd.read_csv(out / name)
        tests = sum(
            int(np.isfinite(table[c].to_numpy(dtype=float)).sum())
            for c in ("coverage_p_exact", "rejection_p_exact")
        )
        flagged = sum(
            int(table[c].astype(str).eq("True").sum()) for c in ("flag_coverage", "flag_rejection")
        )
        got = meta["flags"][name]
        assert got["tests"] == tests and got["flagged"] == flagged
        assert math.isclose(
            got["expected_false_flags_if_nominal"], tests * 0.0026997960632601866, rel_tol=1e-9
        )
    assert set(meta["flags"]) == {"oc_aa.csv", "oc_effect.csv", "oc_robustness.csv"}
    assert meta["flags"]["oc_aa.csv"]["tests"] > 0
    write_slices(root)
    series, _ = oc.build_series(root, synthetic=False, only="robustness", settings=SETTINGS)
    by_name = {s.name: s for s in series}
    for year in (2017, 2018):
        own, prior = oc.load_year(root, year), oc.load_year(root, year - 1)
        utc = own[0]
        out_of_sample = sl.baseline_hour_of_week(utc, sl.fit_baseline(prior[0], prior[1]))
        in_sample = sl.baseline_hour_of_week(utc, sl.fit_baseline(own[0], own[1]))
        got = by_name[f"opsd_{year}"].baseline
        assert np.allclose(got, out_of_sample, atol=1e-12, rtol=0)
        assert not np.allclose(got, in_sample, atol=1e-12, rtol=0)
    assert oc.cmd_oc(root, replicates=2, only="robustness", jobs=1) == 0
    assert lines(root / "results/case03/oc_robustness.csv") == 1387
    write_slices(root, other_source="0" * 64)
    assert oc.cmd_oc(root, replicates=2, only="robustness", jobs=1) == 2
    capsys.readouterr()
    assert main(["oc", "case01", "--only", "L24"]) == 2
    assert "--only" in capsys.readouterr().err


def test_cmd_run(root, capsys):
    assert oc.cmd_run(root, synthetic=True) == 0
    first = capsys.readouterr().out.splitlines()[0]
    assert "source=simulated" in first and "epochs=1458 treated_epochs=723" in first
    path = root / "data/generated/case03_synthetic/run_cell.csv"
    assert lines(path) == 43 and b"\r" not in path.read_bytes()
    table = pd.read_csv(path)
    assert np.allclose(table[table.estimator == "E-G"].truth, -0.02020270732, atol=1e-10)
    assert oc.cmd_run(root) == 0
    captured = capsys.readouterr()
    assert "source=simulated" in captured.out and "scripts/fetch_opsd.py" in captured.err


@pytest.mark.slow
def test_slow_harness_null_rates():
    load = np.exp(np.random.default_rng(201).normal(0.0, 1.0, 1200))
    series = oc.Series("white", load, np.zeros(1200), "main", 1, "test")
    grid = oc.Grid((6,), (1,), (0,), (0.02,), (0.5,), (4, 0.02, 0.5))
    settings = oc.Settings(replicates=400, exact_replicates=0, resamples=19, min_qualifying=30)
    ctx = oc.make_context(series, 6, grid, settings, sl.OC_SEED)
    table = oc.summarise(ctx, oc.run_unit(ctx, 400, jobs=1))
    aa = table[(table.cell == "aa") & (table.outcome == "adjusted")]
    cover = aa[(aa.estimator == "E-B") & (aa.method == "jackknife")].iloc[0]
    reject = aa[aa.estimator == "E-A"].iloc[0]
    note = "implementation check on a white-noise fixture, not an operating characteristic"
    for label, row, rate in (
        ("E-B coverage", cover, "coverage"),
        ("E-A rejection", reject, "rejection"),
    ):
        value, se = getattr(row, rate), getattr(row, rate + "_mc_se")
        print(f"{note}: {label} {value:.4f}, B={row.B}, MC SE {se:.4f}")
    assert 0.9064 <= cover.coverage <= 0.9936
    assert 0.0064 <= reject.rejection <= 0.0936


def test_partial_run_leaves_a_complete_record_untouched(tmp_path):
    record = tmp_path / "rec"
    record.mkdir()
    committed = ROOT / "results" / "case03"
    for path in (*committed.glob("*.csv"), committed / "oc_meta.json"):
        shutil.copy(path, record / path.name)

    def hashes():
        return {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in record.rglob("*")
            if p.is_file()
        }

    before = hashes()
    code = oc.run_grid(record, [tiny_series(41)], TINY, SETTINGS, only="L6", label="rec")
    assert hashes() == before
    assert code == 2


def test_partial_run_into_an_empty_folder_writes_an_incomplete_record(tmp_path):
    assert oc.run_grid(tmp_path, [tiny_series(41)], TINY, SETTINGS, only="L6") == 0
    assert json.loads((tmp_path / "oc_meta.json").read_text())["complete"] is False


@pytest.mark.parametrize("damage", ["truncated", "invalid", "unreadable"])
def test_partial_run_refuses_a_record_it_cannot_read(tmp_path, capsys, damage):
    record = tmp_path / "rec"
    record.mkdir()
    committed = ROOT / "results" / "case03"
    for path in (*committed.glob("*.csv"), committed / "oc_meta.json"):
        shutil.copy(path, record / path.name)
    meta = record / "oc_meta.json"
    if damage == "truncated":
        meta.write_bytes(meta.read_bytes()[: meta.stat().st_size // 2])
    elif damage == "invalid":
        meta.write_text("{not json", encoding="utf-8")
    else:
        meta.unlink()
        meta.mkdir()

    def hashes():
        return {
            p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in record.rglob("*")
            if p.is_file()
        }

    before = hashes()
    try:
        code = oc.run_grid(record, [tiny_series(41)], TINY, SETTINGS, only="L6", label="rec")
    finally:
        assert hashes() == before
    assert code == 2
    assert "could not be read" in capsys.readouterr().err
