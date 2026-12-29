"""Deterministic tests of the daily-effect estimators of the pre-registered Case 04 spec."""

from itertools import combinations

import numpy as np
import pandas as pd
import pytest
from scipy import stats

from abforensics.inference import daily_trend as dt
from abforensics.inference import time_block as tb
from abforensics.inference.means import difference_in_means
from abforensics.simulation import daily_panel as dp

T = np.arange(1, 15)
C = T - 7.5
X = np.column_stack([np.ones(14), C])


def close(got, want, rel=1e-9):
    return np.allclose(got, want, rtol=rel, atol=1e-12)


def panel(y, a, bucket=None):
    y = np.asarray(y, dtype=float)
    n = len(y)
    bucket = np.arange(n) % 5 if bucket is None else np.asarray(bucket)
    return pd.DataFrame(
        {
            "user_id": np.repeat(np.arange(n), 14),
            "bucket": np.repeat(bucket, 14),
            "day": np.tile(T, n),
            "a": np.repeat(np.asarray(a), 14),
            "y": y.ravel(),
        }
    )


def random_arrays(n=30, seed=1):
    rng = np.random.default_rng(seed)
    a = rng.permutation(np.repeat([1, 0], n // 2))
    y = rng.normal(size=(n, 1)) + rng.normal(size=(n, 14)) + np.outer(a, T / 10)
    return y, a


def arm_diff(y, a):
    return y[a == 1].mean(axis=0) - y[a == 0].mean(axis=0)


def summaries(d):
    """(b0, b1, L8) of a daily curve by least squares, without the package."""
    b0, b1 = np.linalg.lstsq(X, d, rcond=None)[0]
    return np.array([b0, b1, d[7:].mean()])


def three(res):
    return [res.b0, res.b1, res.l8]


def iso_min_max(d):
    k = len(d)
    return np.array(
        [max(min(d[i : j + 1].mean() for j in range(t, k)) for i in range(t + 1)) for t in range(k)]
    )


def loop_t(centred, lab):
    d = arm_diff(centred, lab)
    up = np.sum(d**2) - np.sum((d - iso_min_max(d)) ** 2)
    down = np.sum(d**2) - np.sum((d + iso_min_max(-d)) ** 2)
    return max(up, down)


def test_t1_sum_of_squares():
    assert np.sum(C**2) == 227.5 == dt.S
    assert np.array_equal(dt.c, C)


def test_t2_estimands_match_lstsq():
    rng = np.random.default_rng(2)
    for _ in range(20):
        delta = rng.normal(size=14)
        e = dt.estimands(delta)
        assert close([e["b0"], e["b1"], e["l8"]], summaries(delta))
        assert close(e["b0"], delta.mean())


def test_t3_late_window_identity_on_linear_curves():
    rng = np.random.default_rng(3)
    for _ in range(20):
        g, h = rng.normal(size=2)
        e = dt.estimands(g + h * C)
        assert close(e["l8"], e["b0"] + 3.5 * e["b1"])


def test_t4_step_curve():
    e = dt.estimands((T >= 8).astype(float))
    assert close([e["b0"], e["b1"], e["l8"]], [0.5, 7 / 65, 1.0])
    assert close(e["b0"] + 3.5 * e["b1"], 0.5 + 3.5 * 7 / 65)


def test_t5_point_estimates_are_differences_of_user_summaries():
    y, a = random_arrays()
    frame = panel(y, a)
    want = [arm_diff(v, a) for v in (y.mean(axis=1), y @ C / 227.5, y[:, 7:].mean(axis=1))]
    for res in (
        dt.daily_trend_ols(frame),
        dt.daily_trend_jackknife(frame, "user_id"),
        dt.daily_trend_jackknife(frame, "bucket"),
    ):
        assert close([s.estimate for s in three(res)], want)
        assert close(res.daily_effects, arm_diff(y, a))


def test_t6_user_jackknife_is_welch_times_factor():
    y, a = random_arrays(n=40, seed=6)
    res = dt.daily_trend_jackknife(panel(y, a), "user_id")
    for got, v in zip(
        three(res), (y.mean(axis=1), y @ C / 227.5, y[:, 7:].mean(axis=1)), strict=True
    ):
        welch = difference_in_means(v[a == 1], v[a == 0], estimand="x", lift=False)
        assert close(got.variance, welch.standard_error**2 * 39 / 38)
    assert res.b0.critical_value == tb.Z95
    assert close(res.joint_q, -2 * np.log(0.05))


def test_t7_covariance_identity_and_explicit_loops():
    phi = 0.52 ** np.abs(T[:, None] - T[None, :])
    assert abs(sum(C[s] * phi[s, t] for s in range(14) for t in range(14))) < 1e-12
    y, a = random_arrays(n=20, seed=7)
    bucket = np.arange(20) % 6
    frame = panel(y, a, bucket)
    for unit_col, unit in (("user_id", np.arange(20)), ("bucket", bucket)):
        loo = np.array([summaries(arm_diff(y[unit != u], a[unit != u])) for u in np.unique(unit)])
        g = len(loo)
        dev = loo - loo.mean(axis=0)
        cov = (g - 1) / g * dev.T @ dev
        res = dt.daily_trend_jackknife(frame, unit_col)
        assert res.n_units == g
        assert close([s.variance for s in three(res)], np.diag(cov), 1e-6)
        assert close(res.joint_covariance, cov[:2, :2], 1e-6)
        if unit_col == "bucket":
            assert close(res.b0.critical_value, stats.t.ppf(0.975, g - 1))
            assert close(res.joint_q, 2 * (g - 1) / (g - 2) * stats.f.ppf(0.95, 2, g - 2))


def second_labels(a, n_perm, seed):
    drawn = np.random.default_rng(seed).permuted(np.tile(a, (n_perm, 1)), axis=1)
    return np.vstack([a, drawn])


def test_t8_randomisation_p_matches_second_implementation():
    y, _ = random_arrays(n=4, seed=8)
    a = np.array([1, 0, 1, 0])
    res = dt.monotone_trend_test(panel(y, a), 99, 8)
    centred = y - y.mean(axis=1, keepdims=True)
    ts = [loop_t(centred, lab) for lab in second_labels(a, 99, 8)]
    count = sum(t >= ts[0] * (1 - 1e-12) for t in ts[1:])
    assert close(res.statistic, ts[0], 1e-6)
    assert res.count == count and res.n_perm == 99
    assert res.p_value == (1 + count) / 100


def test_t9_common_day_shock_leaves_daily_effects():
    y, a = random_arrays(seed=9)
    shock = np.random.default_rng(90).normal(size=14)
    before = dt.daily_trend_ols(panel(y, a)).daily_effects
    after = dt.daily_trend_ols(panel(y + shock, a)).daily_effects
    assert close(after, before)


def test_t10_arm_by_day_shocks_leave_jackknife_variances():
    y, a = random_arrays(seed=10)
    h = np.random.default_rng(100).normal(size=(2, 14))
    for unit_col in ("user_id", "bucket"):
        before = dt.daily_trend_jackknife(panel(y, a), unit_col)
        after = dt.daily_trend_jackknife(panel(y + h[a], a), unit_col)
        assert close([s.variance for s in three(after)], [s.variance for s in three(before)])
        assert not close(after.b0.estimate, before.b0.estimate)


def test_t11_u_shape_has_zero_estimands_and_constant_lift_leaves_t():
    e = dt.estimands(dp.true_effect("ushape", 0.2))
    assert np.allclose([e["b0"], e["b1"], e["l8"]], 0, rtol=0, atol=1e-12)
    y, a = random_arrays(seed=11)
    before = dt.monotone_trend_test(panel(y, a), 49, 11)
    after = dt.monotone_trend_test(panel(y + 5 * a[:, None], a), 49, 11)
    assert close(after.statistic, before.statistic)


def test_t12_ols_matches_lstsq():
    y, a = random_arrays(seed=12)
    res = dt.daily_trend_ols(panel(y, a))
    d = arm_diff(y, a)
    beta = np.linalg.lstsq(X, d, rcond=None)[0]
    s2 = np.sum((d - X @ beta) ** 2) / 12
    var = s2 * np.diag(np.linalg.inv(X.T @ X))
    assert close([res.b0.estimate, res.b1.estimate], beta)
    assert close([res.b0.variance, res.b1.variance], var)
    assert close(res.joint_covariance, np.diag(var))
    assert close(res.l8.variance, np.var(d[7:], ddof=1) / 7)
    assert round(res.b0.critical_value, 4) == round(res.b1.critical_value, 4) == 2.1788
    assert round(res.l8.critical_value, 4) == 2.4469
    assert round(res.joint_q, 4) == 7.7706
    for s in three(res):
        half = s.critical_value * s.standard_error
        assert close([s.lower, s.upper], [s.estimate - half, s.estimate + half])


def _drop_day(f):
    return f.iloc[1:]


def _twice_day(f):
    return f.assign(day=f["day"].where(f.index != 1, 1))


def _bad_a(f):
    return f.assign(a=f["a"] * 2)


def _a_varies(f):
    return f.assign(a=f["a"].where(f.index != 0, 1 - f["a"]))


def _bucket_varies(f):
    return f.assign(bucket=f["bucket"].where(f.index != 0, 99))


def _nan_y(f):
    return f.assign(y=f["y"].where(f.index != 0))


def _one_treated(f):
    return f.assign(a=(f["user_id"] == 0).astype(int))


@pytest.mark.parametrize(
    "break_frame",
    [
        lambda f: f.drop(columns="bucket"),
        _drop_day,
        _twice_day,
        _bad_a,
        _a_varies,
        _bucket_varies,
        _nan_y,
        lambda f: f.assign(y=f["y"].where(f.index != 0, np.inf)),
        _one_treated,
    ],
)
def test_t13_invalid_input_raises(break_frame):
    y, a = random_arrays(n=8, seed=13)
    bad = break_frame(panel(y, a))
    for call in (
        dt.daily_trend_ols,
        lambda f: dt.daily_trend_jackknife(f, "user_id"),
        lambda f: dt.monotone_trend_test(f, 9, 1),
    ):
        with pytest.raises(ValueError):
            call(bad)


def test_t13_unknown_names_raise():
    y, a = random_arrays(n=8, seed=13)
    with pytest.raises(ValueError, match="unit_col"):
        dt.daily_trend_jackknife(panel(y, a), "day")
    with pytest.raises(ValueError, match="shape"):
        dp.true_effect("spiral", 1.0)
    with pytest.raises(ValueError, match="direction"):
        tb.ship_rule(0.0, 1.0, 0.0, direction="up")


def test_t13_too_few_buckets_raise():
    y, a = random_arrays(n=8, seed=13)
    with pytest.raises(ValueError, match="three buckets"):
        dt.daily_trend_jackknife(panel(y, a, np.arange(8) % 2), "bucket")


def test_t15_large_linear_effect():
    a = np.repeat([1, 0], 20)
    noise = 0.01 * np.random.default_rng(15).normal(size=(40, 14))
    res = dt.monotone_trend_test(panel(noise + np.outer(a, T), a), 199, 15)
    assert res.p_value == 1 / 200


@pytest.fixture(params=["numpy", "array_api_strict"])
def xp(request):
    if request.param == "numpy":
        return np
    return pytest.importorskip("array_api_strict")


def test_t16_array_namespace_parity(xp):
    y, a = random_arrays(seed=16)
    frame = panel(y, a)
    got = dt.monotone_trend_test(frame, 99, 16, xp=xp)
    want = dt.monotone_trend_test(frame, 99, 16)
    assert got.count == want.count and got.p_value == want.p_value
    assert close(got.statistic, want.statistic)


def test_t19_statistic_and_count_against_full_enumeration():
    y, _ = random_arrays(n=6, seed=19)
    a = np.array([1, 0, 1, 1, 0, 0])
    centred = y - y.mean(axis=1, keepdims=True)
    every = np.array(
        [np.isin(np.arange(6), pick).astype(int) for pick in combinations(range(6), 3)]
    )
    want = np.array([loop_t(centred, lab) for lab in every])
    assert len(every) == 20
    assert close(dt._trend_statistics(centred, every)[0], want)
    t_obs = loop_t(centred, a)
    ties = [lab for lab, t in zip(every, want, strict=True) if abs(t - t_obs) <= 1e-12 * t_obs]
    for twin in (a, 1 - a):
        assert any(np.array_equal(twin, lab) for lab in ties)
        assert loop_t(centred, twin) >= t_obs * (1 - 1e-12)
    drawn = second_labels(a, 199, 19)[1:]
    assert any(np.array_equal(row, a) or np.array_equal(row, 1 - a) for row in drawn)
    k = sum(loop_t(centred, row) >= t_obs * (1 - 1e-12) for row in drawn)
    res = dt.monotone_trend_test(panel(y, a), 199, 19)
    assert res.count == k
    assert res.p_value == (1 + k) / 200


@pytest.mark.parametrize("unit_col", ["user_id", "bucket"])
def test_t20_jackknife_matches_row_deletion(unit_col):
    y, a = random_arrays(n=16, seed=20)
    bucket = np.repeat([0, 1, 2, 3], [7, 4, 3, 2])
    frame = panel(y, a, bucket)
    loo = []
    for u in np.unique(frame[unit_col]):
        rest = frame[frame[unit_col] != u]
        means = rest.groupby(["day", "a"])["y"].mean().unstack("a")
        loo.append(summaries((means[1] - means[0]).to_numpy()))
    loo = np.array(loo)
    g = len(loo)
    var = (g - 1) / g * np.sum((loo - loo.mean(axis=0)) ** 2, axis=0)
    res = dt.daily_trend_jackknife(frame, unit_col)
    assert close([s.variance for s in three(res)], var)


def test_t21_undefined_leave_one_out_is_nan_not_dropped():
    y, _ = random_arrays(n=8, seed=21)
    a = np.repeat([1, 0], 4)
    bucket = np.array([7, 7, 7, 7, 1, 1, 2, 2])
    frame = panel(y, a, bucket)
    res = dt.daily_trend_jackknife(frame, "bucket")
    for s in three(res):
        assert np.isnan([s.variance, s.standard_error, s.lower, s.upper]).all()
    assert np.isnan(res.joint_covariance).all()
    assert any("bucket" in w and "7" in w for w in res.warnings)
    assert len(res.warnings) == len(set(res.warnings))
    ols = dt.daily_trend_ols(frame)
    assert [s.estimate for s in three(res)] == [s.estimate for s in three(ols)]
    by_user = dt.daily_trend_jackknife(frame, "user_id")
    assert np.isfinite([s.variance for s in three(by_user)]).all()


def test_t16_statistic_goes_through_the_given_namespace():
    calls = []

    class Counting:
        def __getattr__(self, name):
            return getattr(np, name)

        def matmul(self, *args, **kwargs):
            calls.append("matmul")
            return np.matmul(*args, **kwargs)

        def asarray(self, *args, **kwargs):
            calls.append("asarray")
            return np.asarray(*args, **kwargs)

        def sum(self, *args, **kwargs):
            calls.append("sum")
            return np.sum(*args, **kwargs)

    y, a = random_arrays(seed=16)
    frame = panel(y, a)
    got = dt.monotone_trend_test(frame, 99, 16, xp=Counting())
    want = dt.monotone_trend_test(frame, 99, 16)
    assert (got.count, got.statistic) == (want.count, want.statistic)
    assert set(calls) == {"matmul", "asarray", "sum"}
