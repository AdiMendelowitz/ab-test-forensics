"""Estimators of the daily treatment effect in a balanced 14-day panel randomised by user.

The input frame has one row per user-day: ``user_id``, ``bucket``, ``day`` (1 to 14), ``a``
(0 or 1, fixed per user) and ``y``. The estimands are the lift b0 and trend b1, the least-squares
projection of the daily effect on the centred day index, and the late-window lift L8, the mean
over days 8 to 14. Names and formulas follow the pre-registered Case 04 specification.

References: Bartholomew (1959), A test of homogeneity for ordered alternatives, Biometrika 46;
Haulk, Richardson and Soriano (2026), Testing for Trends in Online Experiments, arXiv 2609.01973;
Efron and Tibshirani (1993), An Introduction to the Bootstrap, chapter 11.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy import stats
from scipy.optimize import isotonic_regression

from abforensics.inference.resampling import jackknife_variance
from abforensics.inference.time_block import Z95, ArmMeanDifference

DAYS = 14
c = np.arange(1, DAYS + 1) - (DAYS + 1) / 2
S = 227.5
_LATE = slice(7, DAYS)
_COLUMNS = ("user_id", "bucket", "day", "a", "y")
_TIE = 1 - 1e-12
_ESTIMANDS = {
    "b0": "mean of the daily effects over days 1 to 14",
    "b1": "least-squares slope of the daily effects on the centred day",
    "l8": "mean of the daily effects over days 8 to 14",
}
_PANEL = "balanced panel, all users enrolled on day 1, assignment fixed per user"


@dataclass(frozen=True)
class IntervalEstimate:
    estimand: str
    estimate: float
    variance: float
    standard_error: float
    critical_value: float
    lower: float
    upper: float


@dataclass(frozen=True)
class DailyTrendResult:
    estimator: str
    estimand: str
    unit: str
    n_units: int
    daily_effects: tuple[float, ...]
    b0: IntervalEstimate
    b1: IntervalEstimate
    l8: IntervalEstimate
    joint_covariance: np.ndarray  # b0 and b1, 2 by 2
    joint_q: float
    assumptions: tuple[str, ...]
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True)
class MonotoneTrendResult:
    statistic: float
    t_up: float
    t_down: float
    count: int
    n_perm: int
    p_value: float
    estimand: str = "none: test of an additive effect constant over days for every user"
    unit: str = "user trajectory"
    assumptions: tuple[str, ...] = (_PANEL, "complete randomisation at the realised arm sizes")
    warnings: tuple[str, ...] = ()


def estimands(delta) -> dict:
    """b0, b1 and L8 of a 14-day effect curve."""
    delta = np.asarray(delta, dtype=float)
    if delta.shape != (DAYS,):
        raise ValueError(f"delta must have {DAYS} values")
    return {
        "b0": float(delta.mean()),
        "b1": float(c @ delta / S),
        "l8": float(delta[_LATE].mean()),
    }


def _check(frame: pd.DataFrame):
    """Return (y of shape (users, 14), a, bucket, user_id), users in ascending user_id order."""
    missing = [col for col in _COLUMNS if col not in frame.columns]
    if missing:
        raise ValueError(f"frame lacks columns {missing}")
    if frame[list(_COLUMNS)].isna().any().any():
        raise ValueError("frame has missing values")
    ordered = frame.sort_values(["user_id", "day"])
    n = len(ordered) // DAYS
    if len(ordered) != n * DAYS or n == 0:
        raise ValueError("each user must have each day 1 to 14 exactly once")
    user, day, a, bucket = (
        ordered[col].to_numpy().reshape(n, DAYS) for col in ("user_id", "day", "a", "bucket")
    )
    y = ordered["y"].to_numpy(dtype=float).reshape(n, DAYS)
    if (
        np.any(day != np.arange(1, DAYS + 1))
        or np.any(user != user[:, :1])
        or len(np.unique(user[:, 0])) != n
    ):
        raise ValueError("each user must have each day 1 to 14 exactly once")
    if not np.isin(a, (0, 1)).all() or np.any(a != a[:, :1]):
        raise ValueError("a must be 0 or 1 and constant within user")
    if np.any(bucket != bucket[:, :1]):
        raise ValueError("bucket must be constant within user")
    if not np.isfinite(y).all():
        raise ValueError("y must be finite")
    a = a[:, 0].astype(int)
    if min(a.sum(), n - a.sum()) < 2:
        raise ValueError("at least two users per arm are required")
    return y, a, bucket[:, 0], user[:, 0]


def _daily_effects(y, a) -> np.ndarray:
    return y[a == 1].mean(axis=0) - y[a == 0].mean(axis=0)


def _interval(name, estimate, variance, critical) -> IntervalEstimate:
    se = math.sqrt(variance)
    return IntervalEstimate(
        estimand=_ESTIMANDS[name],
        estimate=estimate,
        variance=variance,
        standard_error=se,
        critical_value=critical,
        lower=estimate - critical * se,
        upper=estimate + critical * se,
    )


def daily_trend_ols(frame: pd.DataFrame) -> DailyTrendResult:
    """E-A: OLS of the 14 daily effects on the centred day, which treats days as independent."""
    y, a, _, _ = _check(frame)
    d = _daily_effects(y, a)
    point = estimands(d)
    rss = float(np.sum((d - point["b0"] - point["b1"] * c) ** 2))
    s2 = rss / (DAYS - 2)
    late = d[_LATE]
    t12 = float(stats.t.ppf(0.975, DAYS - 2))
    t6 = float(stats.t.ppf(0.975, len(late) - 1))
    variances = (s2 / DAYS, s2 / S, float(late.var(ddof=1) / len(late)))
    return DailyTrendResult(
        estimator="E-A",
        estimand="b0, b1 and L8 of the daily effects",
        unit="day",
        n_units=DAYS,
        daily_effects=tuple(float(v) for v in d),
        b0=_interval("b0", point["b0"], variances[0], t12),
        b1=_interval("b1", point["b1"], variances[1], t12),
        l8=_interval("l8", point["l8"], variances[2], t6),
        joint_covariance=np.diag(variances[:2]),
        joint_q=float(2 * stats.f.ppf(0.95, 2, DAYS - 2)),
        assumptions=(_PANEL, "the 14 daily effects have independent errors"),
    )


def daily_trend_jackknife(frame: pd.DataFrame, unit_col: str) -> DailyTrendResult:
    """E-B (``unit_col="user_id"``) and E-C (``"bucket"``): delete-one-unit jackknife.

    Where deleting one unit would empty an arm, the variances, intervals and joint covariance
    are NaN and a warning names the unit; nothing is dropped or rescaled.
    """
    if unit_col not in ("user_id", "bucket"):
        raise ValueError("unit_col must be 'user_id' or 'bucket'")
    y, a, bucket, user = _check(frame)
    unit = user if unit_col == "user_id" else bucket
    arms = pd.DataFrame({"unit": unit, "t": a, "c": 1 - a}).groupby("unit").sum()
    alone = arms.index[(arms["t"] == a.sum()) | (arms["c"] == len(a) - a.sum())]
    warnings = [
        f"{unit_col} {value}: holds every user of one arm, so the estimate without it is not"
        " defined"
        for value in alone
    ]

    summary = {"b0": y.mean(axis=1), "b1": y @ c / S, "l8": y[:, _LATE].mean(axis=1)}
    summary["b0+b1"] = summary["b0"] + summary["b1"]
    jack = {}
    for name, value in summary.items():
        totals = pd.DataFrame(
            {
                unit_col: unit,
                "y_treated": value * a,
                "n_treated": a,
                "y_control": value * (1 - a),
                "n_control": 1 - a,
            }
        )
        jack[name] = jackknife_variance(
            totals, unit_col, ArmMeanDifference(), estimand=_ESTIMANDS.get(name, "b0 + b1")
        )
    warnings = list(dict.fromkeys(warnings + [w for r in jack.values() for w in r.warnings]))

    n_units = jack["b0"].n_units
    if unit_col == "user_id":
        critical = Z95
        joint_q = -2 * math.log(0.05)
    else:
        if n_units < 3:
            raise ValueError("at least three buckets are required")
        critical = float(stats.t.ppf(0.975, n_units - 1))
        joint_q = float(2 * (n_units - 1) / (n_units - 2) * stats.f.ppf(0.95, 2, n_units - 2))
    d = _daily_effects(y, a)
    point = estimands(d)
    v0, v1 = jack["b0"].variance, jack["b1"].variance
    cov = (jack["b0+b1"].variance - v0 - v1) / 2
    return DailyTrendResult(
        estimator="E-B" if unit_col == "user_id" else "E-C",
        estimand="b0, b1 and L8 of the daily effects",
        unit=unit_col,
        n_units=n_units,
        daily_effects=tuple(float(v) for v in d),
        b0=_interval("b0", point["b0"], v0, critical),
        b1=_interval("b1", point["b1"], v1, critical),
        l8=_interval("l8", point["l8"], jack["l8"].variance, critical),
        joint_covariance=np.array([[v0, cov], [cov, v1]]),
        joint_q=joint_q,
        assumptions=(_PANEL, f"units ({unit_col}) are independent; no arm-by-day shocks"),
        warnings=tuple(warnings),
    )


def _trend_statistics(centred, labels, xp=np):
    """(T, T_up, T_down) for each row of 0/1 labels; all rows treat the same number of users."""
    n, n_treated = labels.shape[1], int(labels[0].sum())
    y = xp.asarray(centred, dtype=xp.float64)
    treated = xp.matmul(xp.asarray(labels, dtype=xp.float64), y)
    control = xp.sum(y, axis=0) - treated
    d = np.asarray(treated / n_treated - control / (n - n_treated))
    total = np.sum(d**2, axis=1)
    up, down = (
        total
        - np.array([np.sum((row - isotonic_regression(row, increasing=inc).x) ** 2) for row in d])
        for inc in (True, False)
    )
    return np.maximum(up, down), up, down


def monotone_trend_test(frame: pd.DataFrame, n_perm: int, seed, xp=np) -> MonotoneTrendResult:
    """E-D: randomisation test for a monotone rise or fall of the daily effect.

    Outcomes are centred within user, whole trajectories are relabelled at the realised arm
    sizes, and the statistic is the larger of the two order-restricted statistics.
    """
    if n_perm < 1:
        raise ValueError("n_perm must be at least 1")
    y, a, _, _ = _check(frame)
    centred = y - y.mean(axis=1, keepdims=True)
    drawn = np.random.default_rng(seed).permuted(np.tile(a, (n_perm, 1)), axis=1)
    t, up, down = _trend_statistics(centred, np.vstack([a, drawn]), xp)
    count = int(np.sum(t[1:] >= t[0] * _TIE))
    return MonotoneTrendResult(
        statistic=float(t[0]),
        t_up=float(up[0]),
        t_down=float(down[0]),
        count=count,
        n_perm=n_perm,
        p_value=(1 + count) / (1 + n_perm),
    )
