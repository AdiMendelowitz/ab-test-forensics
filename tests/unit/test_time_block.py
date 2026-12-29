"""Tests for the Case 03 time-block estimators.

Every expected value comes from the design specification (a quoted figure), a hand case, a closed
form, an enumeration or a plain-loop second implementation written here, never from a second call
of the code under test. The four tests marked slow are implementation checks on a synthetic series
with no intervention; they are not operating-characteristic results.
"""

from __future__ import annotations

import itertools
import math
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from abforensics.inference import time_block as tb
from abforensics.inference.means import difference_in_means
from abforensics.inference.resampling import jackknife_variance
from abforensics.simulation.switchback_load import (
    apply_intervention,
    epoch_assign,
    epoch_layout,
    estimator_truths,
)

FLAT_COINS = np.array([0, 0, 1, 1, 0, 0, 1, 0, 1, 1, 0, 0, 1, 0])
DELTA, RHO = 0.02, 0.5
SOURCE = (
    "Kiefer and Vogelsang (2005), Table I, Bartlett kernel, 97.5% point: "
    "cv(b) = 1.9600 + 2.9694 b + 0.4160 b^2 - 0.5324 b^3, a polynomial fitted to simulated "
    "critical values; coefficients read from the authors' manuscript, journal page not confirmed"
)


def close(a, b, atol=1e-12, rtol=0.0):
    return abs(a - b) <= atol + rtol * abs(b)


def noisy(n_hours, seed):
    return np.random.default_rng(seed).normal(0.0, 1.0, n_hours)


def all_assignments(layout):
    coins = np.array(list(itertools.product([0, 1], repeat=layout.n_epochs)))
    return coins[:, layout.epoch_id]


def plain_ht(y, a, eid, k, resolution, length):
    """Horvitz-Thompson estimate by explicit loops over hours (or periods), p = 1/2."""
    if resolution == "period":
        n = len(y) // length
        y = [float(np.mean(y[j * length : (j + 1) * length])) for j in range(n)]
        a = [a[j * length] for j in range(n)]
        eid = [eid[j * length] for j in range(n)]
        k = 1
    total = 0.0
    for t in range(k, len(y)):
        window = [a[i] for i in range(t - k, t + 1)]
        weight = 0.5 ** (eid[t] - eid[t - k] + 1)
        if all(w == 1 for w in window):
            total += y[t] / weight
        elif all(w == 0 for w in window):
            total -= y[t] / weight
    return total / (len(y) - k)


def plain_bound(u, w, m):
    """The bound's estimator of the design specification, quoted index by index (1-based)."""
    n_units = len(u) // m
    blocks = [sum(u[(c + 1) * m + i] for i in range(m)) for c in range(n_units - 1)]
    total = 8 * blocks[0] ** 2 + 8 * blocks[n_units - 2] ** 2
    for c in range(1, n_units - 2):
        if w[c * m] == w[(c + 1) * m]:
            total += 32 * blocks[c] ** 2
    return total / (len(u) - m) ** 2


def exact_variance(u1, u0, m):
    """The exact variance of the specification from the block sums of the two constant paths."""
    n_units = len(u1) // m
    s1 = [sum(u1[(c + 1) * m + i] for i in range(m)) for c in range(n_units - 1)]
    s0 = [sum(u0[(c + 1) * m + i] for i in range(m)) for c in range(n_units - 1)]

    def a_term(j):
        return s1[j] ** 2 + s0[j] ** 2 + 2 * s1[j] * s0[j]

    total = a_term(0) + a_term(n_units - 2)
    for c in range(1, n_units - 2):
        total += 3 * s1[c] ** 2 + 3 * s0[c] ** 2 + 2 * s1[c] * s0[c]
    for c in range(0, n_units - 2):
        total += 2 * (s1[c] + s0[c]) * (s1[c + 1] + s0[c + 1])
    return total / (len(u1) - m) ** 2


def ols_scores(y, a, keep):
    """Slope and the score a_c e on the retained hours, zero elsewhere (plain loops)."""
    idx = [t for t in range(len(y)) if keep[t]]
    mean_a = sum(a[t] for t in idx) / len(idx)
    mean_y = sum(y[t] for t in idx) / len(idx)
    ss = sum((a[t] - mean_a) ** 2 for t in idx)
    slope = sum((a[t] - mean_a) * y[t] for t in idx) / ss
    score = [0.0] * len(y)
    for t in idx:
        score[t] = (a[t] - mean_a) * (y[t] - (mean_y - slope * mean_a) - slope * a[t])
    return slope, score, ss


@pytest.fixture(scope="module")
def flat():
    layout = epoch_layout(96, 6)
    a = FLAT_COINS[layout.epoch_id]
    load = np.ones(96)
    y = np.log(apply_intervention(load, a, delta=DELTA, rho=RHO, k=4))
    return SimpleNamespace(layout=layout, a=a, y=y, load=load)


def test_p1_identity():
    """Delete-one-hour jackknife of a difference in means against the Welch variance.

    Deleting a treated hour i moves the difference by (m1 - y_i) / (n1 - 1) and deleting a control
    hour j by (y_j - m0) / (n0 - 1). Each set of shifts sums to zero, so the mean of the
    leave-one-out values is the full estimate and, with Var_J = (n - 1) / n * sum of squared shifts,
    Var_J = (n - 1) / n * (s1^2 / (n1 - 1) + s0^2 / (n0 - 1)). At n1 = n0 = n / 2 this is
    (n - 1) / (n - 2) times the Welch variance s1^2 / n1 + s0^2 / n0.
    """
    n = 600
    y = noisy(n, 21)
    for n1 in (300, 250):
        a = (np.arange(n) < n1).astype(int)
        frame = pd.DataFrame(
            {"hour": np.arange(n), "y_treated": y * a, "n_treated": a}
            | {"y_control": y * (1 - a), "n_control": 1 - a}
        )
        jk = jackknife_variance(frame, "hour", tb.ArmMeanDifference(), estimand="p1").variance
        t, c = y[a == 1], y[a == 0]
        if n1 == 300:
            welch = difference_in_means(t, c, estimand="p1", analysis_unit="hour")
            expected = welch.standard_error**2 * (n - 1) / (n - 2)
        else:
            expected = (n - 1) / n * (t.var(ddof=1) / (len(t) - 1) + c.var(ddof=1) / (len(c) - 1))
        assert abs(jk - expected) <= 1e-9 * abs(expected)


def test_epoch_difference_point_and_flat_value(flat):
    y = noisy(240, 22)
    asg = epoch_assign(240, 6, 23)
    eid, pos = asg.layout.epoch_id, asg.layout.epoch_position
    for w in (0, 2):
        eb = tb.epoch_difference(y, asg.a, eid, pos, washout=w)
        ed = tb.hac_difference(y, asg.a, pos, bandwidth=6, washout=w)
        assert close(eb.estimate, ed.estimate)
        assert close(tb.epoch_difference(y + 7.0, asg.a, eid, pos, washout=w).estimate, eb.estimate)
        assert close(
            tb.hac_difference(y + 7.0, asg.a, pos, bandwidth=6, washout=w).estimate, ed.estimate
        )
    r = tb.epoch_difference(
        flat.y, flat.a, flat.layout.epoch_id, flat.layout.epoch_position, washout=4
    )
    assert close(r.estimate, math.log(1 - DELTA + RHO * DELTA))
    assert abs(r.estimate - (-0.010050)) <= 5e-7
    assert (r.n_epochs, r.n_hours, r.n_hours_dropped) == (14, 40, 56)  # 4 dropped per epoch


def test_no_variance_when_an_arm_can_empty(flat):
    eid, pos = flat.layout.epoch_id, flat.layout.epoch_position
    coins = np.zeros(14, dtype=int)
    coins[5] = 1
    a = coins[eid]
    y = noisy(96, 36)
    for variance in ("jackknife", "one_dependent"):
        r = tb.epoch_difference(y, a, eid, pos, variance=variance)
        assert r.status == "no_variance"
        assert r.estimate is not None and math.isfinite(r.estimate)
        assert (r.variance, r.lower, r.upper, r.reject, r.p_value) == (None,) * 5
    none = tb.epoch_difference(y, 0 * a, eid, pos)
    assert none.status == "undefined" and none.estimate is None
    with pytest.raises(ValueError):
        tb.epoch_difference(y, a, eid, pos, washout=6)


def test_one_dependent_variance_by_hand_and_enumeration():
    """The mean of V over every coin vector is the design variance of the sum of the terms.

    Terms u_e = p_e z_e + q_e z_(e-1) + s_e z_e z_(e-1) have zero mean and depend on two adjacent
    coins only, so terms two apart are independent and V = sum of u_e^2 plus twice the adjacent
    products has the variance of their sum as its expectation. The identity needs zero-mean terms.
    """
    assert tb.one_dependent_variance([1, 2, 3]) == (30, 0)
    assert tb.one_dependent_variance([1, -1, 1, -1]) == (-2, 1)
    rng = np.random.default_rng(24)
    p, q, s = rng.normal(size=8), rng.normal(size=8), rng.normal(size=8)
    z = 2 * np.array(list(itertools.product([0, 1], repeat=8))) - 1
    z_prev = np.concatenate((np.zeros((256, 1)), z[:, :-1]), axis=1)
    u = p * z + q * z_prev + s * z * z_prev
    v, _ = tb.one_dependent_variance(u)
    enumerated = np.mean((u.sum(axis=1) - u.sum(axis=1).mean()) ** 2)
    assert close(v.mean(), enumerated, rtol=1e-12)


def test_epoch_one_dependent_contributions():
    y = noisy(1200, 25)
    asg = epoch_assign(1200, 6, 26)
    eid, pos = asg.layout.epoch_id, asg.layout.epoch_position
    u = tb._epoch_contributions(y, asg.a, eid, pos > 0)
    assert abs(u.sum()) < 1e-12
    jk = tb.epoch_difference(y, asg.a, eid, pos).variance
    assert abs((u**2).sum() - jk) <= 0.05 * jk
    lay = epoch_layout(24, 2)
    coins = np.array([0, 0, 0, 0, 0, 0, 0, 1, 1, 0])
    yf = np.array([-1, 1, -1, 1, -1, 1, -1, -1, 1, 1], dtype=float)[lay.epoch_id]
    a = coins[lay.epoch_id]
    uf = tb._epoch_contributions(yf, a, lay.epoch_id, lay.epoch_position > 0)
    assert close(tb.one_dependent_variance(uf)[0], -0.3)
    r = tb.epoch_difference(yf, a, lay.epoch_id, lay.epoch_position, variance="one_dependent")
    assert r.status == "fallback" and close(r.estimate, 0.0) and close(r.variance, 95 / 48)


def test_bartlett_sum_by_hand():
    for m, expected in ((1, 14.0), (2, 22.0), (3, 80 / 3)):
        assert close(tb.bartlett_long_run_sum([1, 2, 3], m), expected)
    for bad in (0, 4):
        with pytest.raises(ValueError):
            tb.bartlett_long_run_sum([1, 2, 3], bad)


def test_hac_reductions():
    y = noisy(60, 27)
    asg = epoch_assign(60, 2, 28)
    pos, a = asg.layout.epoch_position, asg.a
    slope, score, ss = ols_scores(y, a, [True] * 60)
    one = tb.hac_difference(y, a, pos, bandwidth=1)
    assert close(one.variance, sum(x * x for x in score) / ss**2, rtol=1e-12)
    assert close(one.estimate, slope)
    keep = [bool(x) for x in pos > 1]
    for washout, flags in ((0, [True] * 60), (1, keep)):
        slope, score, ss = ols_scores(y, a, flags)
        total = sum(
            (1 - abs(j) / 5) * score[t] * score[t - j]
            for t in range(60)
            for j in range(-4, 5)
            if 0 <= t - j < 60
        )
        r = tb.hac_difference(y, a, pos, bandwidth=5, washout=washout)
        assert close(r.variance, total / ss**2, rtol=1e-12)
        assert close(r.b, 5 / 60, atol=1e-15)
        assert r.n_hours_dropped == 60 - sum(flags)
        # 1.9600 + 2.9694 / 12 + 0.4160 / 144 - 0.5324 / 1728, by hand
        assert abs(r.critical_value - 2.2100308) <= 5e-7
        assert close(r.upper - r.estimate, r.critical_value * math.sqrt(r.variance), rtol=1e-12)
        assert r.reject == (abs(r.estimate) > r.upper - r.estimate)
        assert r.p_value is None
    assert one.notes and not tb.hac_difference(y, a, pos, bandwidth=5).notes  # b < 0.02 or not


def test_fixed_b_values():
    for ms, expected in (
        ((1, 2, 4, 6, 12, 24), (1.9603, 1.9607, 1.9614, 1.9620, 1.9641, 1.9681)),
        ((2, 4, 8, 12, 24, 48), (1.9607, 1.9614, 1.9627, 1.9641, 1.9681, 1.9763)),
    ):
        for m, value in zip(ms, expected, strict=True):
            assert abs(tb.fixed_b_critical_value(m / 8760)[0] - value) <= 5e-5
    for b, value in ((0.02, 2.0196), (0.1, 2.2606), (1.0, 4.8130)):
        assert abs(tb.fixed_b_critical_value(b)[0] - value) <= 5e-5
    assert tb.fixed_b_critical_value(0.1)[1] == SOURCE == tb.FIXED_B_SOURCE
    for bad in ({"b": 0.1, "level": 0.95}, {"b": 0.0}, {"b": 1.5}):
        with pytest.raises(ValueError):
            tb.fixed_b_critical_value(**bad)


@pytest.mark.parametrize(
    ("resolution", "hours", "length", "k"), [("hour", 12, 2, 2), ("period", 24, 4, 2)]
)
def test_ht_enumeration(resolution, hours, length, k):
    load = np.exp(np.random.default_rng(29).normal(10.0, 0.2, hours))
    layout = epoch_layout(hours, length)
    rows = all_assignments(layout)
    assert rows.shape[0] == 16
    kw = {"delta": DELTA, "rho": RHO, "k": k}
    eid = layout.epoch_id
    is_period = resolution == "period"
    unit_a, unit_eid, lag = (rows[:, ::length], eid[::length], 1) if is_period else (rows, eid, k)
    probs = tb._window_probabilities(unit_eid, lag, 0.5)
    assert np.isnan(probs[:lag]).all()
    for t in range(lag, unit_a.shape[1]):
        window = unit_a[:, t - lag : t + 1]
        assert (window == 1).all(axis=1).mean() == probs[t]
        assert (window == 0).all(axis=1).mean() == probs[t]
    estimates, bounds, plain = [], [], []
    for a in rows:
        y = np.log(apply_intervention(load, a, **kw))
        r = tb.lag_p_effect(y, a, eid, k=k, resolution=resolution, L=length)
        assert r.status == "ok"
        if r.variance is not None and r.variance > 0:
            se = math.sqrt(r.variance)
            assert close(r.p_value, 2 * stats.norm.sf(abs(r.estimate) / se), rtol=1e-12)
            assert r.reject == (r.p_value < 0.05)
            assert close(r.upper - r.estimate, 1.959964 * se, rtol=1e-12)
        estimates.append(r.estimate)
        bounds.append(r.variance)
        unit = y.reshape(-1, length).mean(axis=1) if is_period else y
        w = a[::length] if is_period else a
        plain.append(plain_bound(list(unit), list(w), 1 if is_period else k))
        assert close(r.estimate, plain_ht(y, a, eid, k, resolution, length))
    truths = estimator_truths(load, layout, k=k, w=0, delta=DELTA, rho=RHO)
    assert close(np.mean(estimates), truths["E-E-period" if is_period else "E-E-hour"])
    y1 = np.log(apply_intervention(load, np.ones(hours), **kw))
    y0 = np.log(load)
    if is_period:
        y1, y0 = y1.reshape(-1, length).mean(axis=1), y0.reshape(-1, length).mean(axis=1)
    exact = exact_variance(list(y1), list(y0), 1 if is_period else k)
    enumerated = np.mean((np.array(estimates) - np.mean(estimates)) ** 2)
    print(f"{resolution}: enumerated variance {enumerated!r} exact variance {exact!r}")
    assert abs(enumerated - exact) <= 1e-12 * abs(exact)
    for got, want in zip(bounds, plain, strict=True):
        assert abs(got - want) <= 1e-12 * abs(want)
    assert np.mean(bounds) >= enumerated - 1e-12


def test_lag_p_effect_limits():
    layout = epoch_layout(48, 6)
    y, a = noisy(48, 37), epoch_assign(48, 6, 38).a
    for p in (0.0, 1.0):
        with pytest.raises(ValueError):
            tb.lag_p_effect(y, a, layout.epoch_id, k=2, resolution="hour", L=2, p=p)
    with pytest.raises(ValueError, match="k <= L"):
        tb.lag_p_effect(y, a, layout.epoch_id, k=4, resolution="period", L=2)
    r = tb.lag_p_effect(y, a, layout.epoch_id, k=4, resolution="hour", L=6)
    assert r.variance is None and r.status == "ok" and r.notes and r.estimate is not None
    r_half = tb.lag_p_effect(y, a, layout.epoch_id, k=2, resolution="period", L=6, p=0.3)
    assert r_half.variance is None and "p = 0.5" in r_half.notes[0]
    zero = tb.lag_p_effect(np.zeros(48), a, layout.epoch_id, k=2, resolution="period", L=6)
    assert zero.status == "no_variance"


def test_baseline_invariance_by_enumeration():
    k, length = 2, 4
    layout = epoch_layout(24, length)
    rows = all_assignments(layout)
    y, h = noisy(24, 30), noisy(24, 31)
    eid, pos = layout.epoch_id, layout.epoch_position

    def estimators(series, a):
        out = {}
        arm_t, arm_c = series[k:][a[k:] == 1], series[k:][a[k:] == 0]
        if len(arm_t) >= 2 and len(arm_c) >= 2:
            out["E-A"] = difference_in_means(arm_t, arm_c, estimand="x").absolute_difference
        results = {
            "E-B": tb.epoch_difference(series, a, eid, pos),
            "E-C": tb.epoch_difference(series, a, eid, pos, variance="one_dependent"),
            "E-D": tb.hac_difference(series, a, pos, bandwidth=length),
            "E-E-period": tb.lag_p_effect(series, a, eid, k=k, resolution="period", L=length),
            "E-E-hour": tb.lag_p_effect(series, a, eid, k=k, resolution="hour", L=length),
            "E-F": tb.exposure_contrast(
                series, a, eid, pos, k=k, contrast="hajek", variance="welch"
            ),
            "E-G": tb.exposure_contrast(
                series, a, eid, pos, k=k, contrast="switch_on", variance="welch"
            ),
            "E-H": tb.exposure_contrast(
                series, a, eid, pos, k=k, contrast="exit", variance="welch"
            ),
        }
        out.update({n: r.estimate for n, r in results.items() if r.status != "undefined"})
        return out

    raw = [estimators(y, a) for a in rows]
    adj = [estimators(y - h, a) for a in rows]
    for name in ("E-A", "E-B", "E-C", "E-D", "E-E-period", "E-E-hour", "E-F", "E-G", "E-H"):
        idx = [i for i in range(16) if name in raw[i]]
        assert idx == [i for i in range(16) if name in adj[i]]
        diff = (
            np.mean([raw[i][name] for i in idx]) - np.mean([adj[i][name] for i in idx])
            if idx
            else float("nan")
        )
        print(f"{name}: defined {len(idx)} of 16, mean(raw) - mean(adjusted) = {diff!r}")
        if name not in ("E-G", "E-H"):
            assert idx and abs(diff) <= 1e-12


def test_switch_on_and_exit_defined_counts_by_enumeration():
    k = 2
    for hours, length, expected in ((16, 2, 3), (24, 2, None)):
        layout = epoch_layout(hours, length)
        coins = np.array(list(itertools.product([0, 1], repeat=layout.n_epochs)))
        rows = coins[:, layout.epoch_id]
        eid, pos = layout.epoch_id, layout.epoch_position
        raw, adj = noisy(hours, 30), noisy(hours, 30) - noisy(hours, 31)
        counts = {"E-G": 0, "E-H": 0}
        plain = {"E-G": 0, "E-H": 0}
        diffs = {"E-G": ([], []), "E-H": ([], [])}
        for c, a in zip(coins, rows, strict=True):
            pairs = [(c[i - 1], c[i]) for i in range(1, len(c))]
            n00 = pairs.count((0, 0))
            plain["E-G"] += pairs.count((0, 1)) >= 2 and n00 >= 2
            plain["E-H"] += pairs.count((1, 0)) >= 2 and n00 >= 2
            for name, contrast in (("E-G", "switch_on"), ("E-H", "exit")):
                got = [
                    tb.exposure_contrast(s, a, eid, pos, k=k, contrast=contrast, variance="welch")
                    for s in (raw, adj)
                ]
                assert got[0].status == got[1].status
                if got[0].status != "undefined":
                    counts[name] += 1
                    diffs[name][0].append(got[0].estimate)
                    diffs[name][1].append(got[1].estimate)
        assert counts == plain and counts["E-G"] > 0 and counts["E-H"] > 0
        if expected is not None:
            assert counts == {"E-G": expected, "E-H": expected} and len(coins) == 64
        else:
            for name, (r, s) in diffs.items():
                diff = np.mean(r) - np.mean(s)
                print(
                    f"{name}: defined {counts[name]} of 1024, mean(raw) - mean(adjusted) = {diff!r}"
                )


def test_exposure_contrasts_on_the_flat_series(flat):
    eid, pos, k = flat.layout.epoch_id, flat.layout.epoch_position, 4

    def run(series, contrast, variance):
        return tb.exposure_contrast(
            series, flat.a, eid, pos, k=k, contrast=contrast, variance=variance
        )

    truths = estimator_truths(flat.load, flat.layout, k=k, w=0, delta=DELTA, rho=RHO)
    assert close(run(flat.y, "hajek", "welch").estimate, math.log(1 - DELTA + RHO * DELTA))
    on = run(flat.y, "switch_on", "jackknife")
    assert close(on.estimate, math.log(1 - DELTA)) and on.n_qualifying == (4, 3)
    out = run(flat.y, "exit", "one_dependent")
    assert abs(out.estimate - 0.0043176) <= 1e-7
    assert close(out.estimate, truths["E-H"]) and out.n_qualifying == (4, 3)
    assert close(on.estimate, truths["E-G"])
    y = noisy(96, 32)
    a, starts = flat.a, flat.layout.points - 1
    g1 = [y[t] for t in range(k, 96) if all(a[t - k : t + 1] == 1)]
    g0 = [y[t] for t in range(k, 96) if all(a[t - k : t + 1] == 0)]
    on1, on0, ex1, ex0 = [], [], [], []
    for s in starts[1:]:
        before = a[s - k : s]
        if a[s] == 1 and all(before == 0):
            on1.append(y[s])
        if a[s] == 0 and all(before == 0):
            on0.append(y[s])
            ex0.append(y[s : s + k].mean())
        if a[s] == 0 and all(before == 1):
            ex1.append(y[s : s + k].mean())
    for contrast, (t, c) in (("hajek", (g1, g0)), ("switch_on", (on1, on0)), ("exit", (ex1, ex0))):
        r = run(y, contrast, "welch")
        want = difference_in_means(t, c, estimand="x", analysis_unit="epoch").standard_error ** 2
        assert close(r.variance, want, rtol=1e-12)
        assert close(r.estimate, np.mean(t) - np.mean(c))
    n1, n0 = len(on1), len(on0)
    s1, s0 = np.std(on1, ddof=1), np.std(on0, ddof=1)
    n = n1 + n0
    want = (n - 1) / n * (s1**2 / (n1 - 1) + s0**2 / (n0 - 1))
    assert close(run(y, "switch_on", "jackknife").variance, want, atol=0.0, rtol=1e-9)
    for contrast, variance in (("hajek", "jackknife"), ("switch_on", "one_dependent")):
        with pytest.raises(ValueError):
            run(y, contrast, variance)
    with pytest.raises(ValueError):
        tb.exposure_contrast(y, a, eid, pos, k=7, contrast="exit", variance="welch")


def test_exit_one_dependent_hand_case(flat):
    eid, pos = flat.layout.epoch_id, flat.layout.epoch_position
    vals = np.array([0, 2, 0, 0, 1, 4, 0, 3, 0, 0, 5, 6, 0, 7], dtype=float)
    y = vals[eid]

    def run(series, contrast, variance):
        return tb.exposure_contrast(
            series, flat.a, eid, pos, k=4, contrast=contrast, variance=variance
        )

    dep = run(y, "exit", "one_dependent")
    assert close(dep.estimate, 0.0) and dep.status == "ok"
    assert close(dep.variance, 65 / 36, atol=0.0, rtol=1e-12)
    assert close(run(y, "exit", "welch").variance, 3.0, atol=0.0, rtol=1e-12)
    zeros = np.zeros(96)
    assert run(zeros, "exit", "one_dependent").status == "fallback"
    assert run(zeros, "hajek", "one_dependent").status == "no_variance"
    # E-F: u_e of the M26-B brief, hours counted in their own epoch, then V by plain loops
    y = noisy(96, 32)
    a, k = flat.a, 4
    g1 = [t for t in range(k, 96) if all(a[t - k : t + 1] == 1)]
    g0 = [t for t in range(k, 96) if all(a[t - k : t + 1] == 0)]
    m1, m0 = np.mean(y[g1]), np.mean(y[g0])
    u = [0.0] * 14
    for t in g1:
        u[eid[t]] += (y[t] - m1) / len(g1)
    for t in g0:
        u[eid[t]] -= (y[t] - m0) / len(g0)
    v = sum(x * x for x in u) + 2 * sum(u[i] * u[i + 1] for i in range(13))
    assert v > 0
    assert close(run(y, "hajek", "one_dependent").variance, v, atol=0.0, rtol=1e-12)


def test_result_row_and_interval():
    r = tb.TimeBlockResult(estimator="X", estimand="y", n_qualifying=(4, 3), notes=("a", "b"))
    row = r.as_row()
    assert (row["n_qualifying_first"], row["n_qualifying_second"], row["notes"]) == (4, 3, "a; b")
    assert "n_qualifying" not in row and row["status"] == "ok"
    lo, hi = tb.normal_interval(1.0, 4.0)
    assert close(lo, 1.0 - 1.959964 * 2) and close(hi, 1.0 + 1.959964 * 2)
    assert close(tb.normal_interval(0.0, 1.0, 0.8)[1], stats.norm.ppf(0.9))
    for bad in ({"variance": -1.0}, {"variance": float("nan")}, {"variance": 1.0, "level": 1.0}):
        with pytest.raises(ValueError):
            tb.normal_interval(0.0, **bad)


def test_ship_rule_and_rectangle():
    floor = tb.SHIP_FLOOR
    assert floor == math.log(0.995)
    assert tb.ship_rule(floor - 0.02, floor) == "ship"
    assert tb.ship_rule(floor - 0.01, floor + 1e-9) == "continue"
    assert tb.ship_rule(floor, floor + 0.01) == "continue"
    assert tb.ship_rule(floor + 1e-9, floor + 0.01) == "hold"
    r0 = tb.TimeBlockResult(estimator="E-G", estimand="tau_0", estimate=-0.02, variance=1e-4)
    r1 = tb.TimeBlockResult(estimator="E-H", estimand="tau_1", estimate=0.004, variance=4e-6)
    rect = tb.bonferroni_rectangle(r0, r1)
    z = stats.norm.ppf(0.9875)
    assert rect["level_each"] == 0.975
    assert close(rect["tau_0"][1] - -0.02, z * 0.01) and close(0.004 - rect["tau_1"][0], z * 0.002)
    assert tb.rectangle_covers(rect, -0.02, 0.004)
    assert not tb.rectangle_covers(rect, -0.02 + 0.03, 0.004)
    assert not tb.rectangle_covers(rect, -0.02, 0.004 + 0.01)


def test_ship_rule_benefit_direction():
    def rule(lower, upper):
        return tb.ship_rule(lower, upper, 0.0, direction="benefit")

    assert rule(0.0, 0.1) == "ship"
    assert rule(-0.1, 0.0) == "continue"
    assert rule(-0.2, -0.1) == "hold"
    assert rule(-0.1, 0.1) == "continue"
    assert rule(float("nan"), float("nan")) == "continue"


def _exact_rows(seed_sequence, n_rows, n_epochs):
    return np.random.default_rng(seed_sequence).random((n_rows, n_epochs)) < 0.5


@pytest.mark.parametrize("resolution", ["hour", "period"])
def test_exact_test_matches_a_loop(resolution):
    length, k, reps = 4, 2, 99
    layout = epoch_layout(48, length)
    y = noisy(48, 34)
    eid = layout.epoch_id
    ss = np.random.SeedSequence(33, spawn_key=(4, 0, 1))
    coins = _exact_rows(ss, reps, layout.n_epochs)
    est = sorted(abs(plain_ht(y, c[eid], eid, k, resolution, length)) for c in coins)
    observed = (est[49] + est[50]) / 2
    expected = (1 + sum(e >= observed for e in est)) / (1 + reps)
    kw = {"k": k, "resolution": resolution, "L": length, "seed_sequence": ss, "R": reps}
    p_value, n_reps = tb.ht_exact_test(y, eid, observed_abs=observed, **kw)
    assert n_reps == reps and close(p_value, expected, atol=1e-15)
    assert tb.ht_exact_test(y, eid, observed_abs=0.0, **kw)[0] == 1.0
    for bad in (float("inf"), float("nan")):
        with pytest.raises(ValueError, match="observed_abs"):
            tb.ht_exact_test(y, eid, observed_abs=bad, **kw)


@pytest.fixture(params=["numpy", "array_api_strict"])
def xp(request):
    if request.param == "numpy":
        return np
    return pytest.importorskip("array_api_strict")


def test_array_namespace_parity(xp):
    rng = np.random.default_rng(40)
    u = rng.normal(size=(5, 9))
    v, n_bad = tb.one_dependent_variance(xp.asarray(u), xp=xp)
    for row, got in zip(u, np.asarray(v), strict=True):
        want = sum(x * x for x in row) + 2 * sum(row[i] * row[i + 1] for i in range(8))
        assert abs(got - want) <= 1e-12 * abs(want)
    assert n_bad == int(sum(np.asarray(v) <= 0))
    s = rng.normal(size=30)
    for m in (1, 4, 30):
        want = sum(
            (1 - abs(j) / m) * s[t] * s[t - j]
            for t in range(30)
            for j in range(-(m - 1), m)
            if 0 <= t - j < 30
        )
        assert abs(tb.bartlett_long_run_sum(xp.asarray(s), m, xp=xp) - want) <= 1e-12 * abs(want)
    layout = epoch_layout(48, 4)
    eid, y = layout.epoch_id, noisy(48, 41)
    coins = _exact_rows(np.random.SeedSequence(42), 6, layout.n_epochs)
    rows = coins[:, eid]
    for resolution in ("hour", "period"):
        kw = {"k": 2, "resolution": resolution, "L": 4}
        got = tb._ht_estimates(xp.asarray(y), xp.asarray(rows), eid, p=0.5, xp=xp, **kw)
        for a, g in zip(rows, np.asarray(got), strict=True):
            want = plain_ht(y, a, eid, 2, resolution, 4)
            assert abs(g - want) <= 1e-12 * max(abs(want), 1e-3)
        ss = np.random.SeedSequence(43)
        p_xp, _ = tb.ht_exact_test(
            xp.asarray(y), eid, observed_abs=0.05, seed_sequence=ss, R=40, xp=xp, **kw
        )
        p_np, _ = tb.ht_exact_test(y, eid, observed_abs=0.05, seed_sequence=ss, R=40, **kw)
        assert p_xp == p_np


def _series():
    return noisy(1200, 101)


def _draw(length, r, hours=1200):
    return epoch_assign(hours, length, np.random.SeedSequence(102, spawn_key=(length, r)))


def _report(name, cover, estimates, n_draws):
    mcse = math.sqrt(0.05 * 0.95 / n_draws)
    print(
        f"{name}: coverage of zero {cover:.4f}, B={n_draws}, MC SE {mcse:.5f}, "
        f"mean estimate {np.mean(estimates):.3e}, sd {np.std(estimates, ddof=1):.4f}"
    )


@pytest.mark.slow
def test_slow_epoch_jackknife_null():
    y, n_draws, hits, est = _series(), 2000, 0, []
    for r in range(n_draws):
        asg = _draw(6, r)
        lay = asg.layout
        res = tb.epoch_difference(y, asg.a, lay.epoch_id, lay.epoch_position, washout=0)
        assert res.status == "ok"
        hits += res.lower <= 0 <= res.upper
        est.append(res.estimate)
    _report("S1 E-B L=6 w=0", hits / n_draws, est, n_draws)
    assert abs(np.mean(est)) <= 4 * np.std(est, ddof=1) / math.sqrt(n_draws)
    assert 0.9305 <= hits / n_draws <= 0.9695


@pytest.mark.slow
def test_slow_hac_null_hour_coins():
    y, n_draws, hits, est = _series(), 2000, 0, []
    for r in range(n_draws):
        asg = _draw(1, r)
        res = tb.hac_difference(y, asg.a, asg.layout.epoch_position, bandwidth=4)
        assert res.status == "ok"
        hits += res.lower <= 0 <= res.upper
        est.append(res.estimate)
    _report("S2 E-D L=1 bandwidth 4", hits / n_draws, est, n_draws)
    assert 0.9305 <= hits / n_draws <= 0.9695


@pytest.mark.slow
def test_slow_ht_period_null():
    y, n_draws, hits, est = _series(), 2000, 0, []
    for r in range(n_draws):
        asg = _draw(6, r)
        res = tb.lag_p_effect(y, asg.a, asg.layout.epoch_id, k=4, resolution="period", L=6)
        assert res.status == "ok"
        hits += res.lower <= 0 <= res.upper
        est.append(res.estimate)
    _report("S3 E-E-period L=6 k=4", hits / n_draws, est, n_draws)
    assert abs(np.mean(est)) <= 4 * np.std(est, ddof=1) / math.sqrt(n_draws)
    assert hits / n_draws >= 0.9305


@pytest.mark.slow
def test_slow_exact_test_size():
    y, n_draws, rejects = noisy(240, 103), 400, 0
    for r in range(n_draws):
        asg = _draw(6, r, hours=240)
        eid = asg.layout.epoch_id
        observed = abs(tb.lag_p_effect(y, asg.a, eid, k=4, resolution="period", L=6).estimate)
        ss = np.random.SeedSequence(102, spawn_key=(6, r, 1))
        p_value, _ = tb.ht_exact_test(
            y, eid, k=4, resolution="period", L=6, observed_abs=observed, seed_sequence=ss, R=199
        )
        rejects += p_value <= 0.05
    rate = rejects / n_draws
    mcse = math.sqrt(0.05 * 0.95 / n_draws)
    print(f"S4 exact test size: rejection {rate:.4f}, B={n_draws}, R=199, MC SE {mcse:.5f}")
    assert 0.0064 <= rate <= 0.0936
