"""Estimators for a switchback experiment whose randomised unit is a block of hours, each with a
variance that respects that unit or is labelled naive.

Every function reads arrays from one hourly frame (outcome, assignment, epoch id, epoch position)
and returns a result that carries a status, so a draw that cannot be analysed is counted instead of
raising; invalid input raises. The exposure contrasts and the window helpers run on numpy; the
other array functions take an array namespace `xp`, with numpy at the pandas and Welch boundary.

References: Bojinov, Simchi-Levi and Zhao (2023), Design and Analysis of Switchback Experiments,
Management Science 69(7), 3759 to 3777. Kiefer and Vogelsang (2005), A New Asymptotic Theory for
Heteroskedasticity-Autocorrelation Robust Tests, Econometric Theory 21(6), 1130 to 1164. Efron and
Tibshirani (1993), An Introduction to the Bootstrap, chapter 11.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, fields

import numpy as np
import pandas as pd
from scipy import stats

from abforensics.inference.means import difference_in_means
from abforensics.inference.resampling import jackknife_variance

Z95 = 1.959964
FIXED_B_COEFFICIENTS = (1.9600, 2.9694, 0.4160, -0.5324)
FIXED_B_SOURCE = (
    "Kiefer and Vogelsang (2005), Table I, Bartlett kernel, 97.5% point: "
    "cv(b) = 1.9600 + 2.9694 b + 0.4160 b^2 - 0.5324 b^3, a polynomial fitted to simulated "
    "critical values; coefficients read from the authors' manuscript, journal page not confirmed"
)
SHIP_FLOOR = math.log(1 - 0.005)
_GRID_START = 0.02
_JACKKNIFE_ESTIMAND = "tau_p on retained hours"


@dataclass(frozen=True, kw_only=True)
class TimeBlockResult:
    """One estimator on one draw. Fields that do not apply are None."""

    estimator: str
    estimand: str
    variance_method: str | None = None
    estimate: float | None = None
    variance: float | None = None
    standard_error: float | None = None
    critical_value: float | None = None
    critical_value_source: str | None = None
    lower: float | None = None
    upper: float | None = None
    reject: bool | None = None
    p_value: float | None = None
    status: str = "ok"  # "ok", "fallback", "no_variance" or "undefined"
    n_epochs: int | None = None
    n_hours: int | None = None
    n_hours_dropped: int | None = None
    n_qualifying: tuple[int, int] | None = None
    b: float | None = None
    notes: tuple[str, ...] = ()

    def as_row(self) -> dict:
        """One flat row; a caller writing floats uses the house format "%.10g"."""
        row = {}
        for f in fields(self):
            value = getattr(self, f.name)
            if f.name == "n_qualifying":
                first, second = value if value is not None else (None, None)
                row["n_qualifying_first"], row["n_qualifying_second"] = first, second
            elif f.name == "notes":
                row["notes"] = "; ".join(value)
            else:
                row[f.name] = value
        return row


def normal_interval(estimate, variance, level=0.95) -> tuple[float, float]:
    """estimate +/- z sqrt(variance), z = 1.959964 at level 0.95 and the normal quantile else."""
    if not 0 < level < 1:
        raise ValueError(f"level must lie in (0, 1), got {level}")
    if not variance >= 0:
        raise ValueError(f"variance must be non-negative, got {variance}")
    z = Z95 if level == 0.95 else float(stats.norm.ppf(0.5 + level / 2))
    half = z * math.sqrt(variance)
    return estimate - half, estimate + half


def _normal_fields(estimate: float, variance: float) -> dict:
    """Variance, interval, rejection and p-value on the normal critical value."""
    se = math.sqrt(variance)
    lower, upper = normal_interval(estimate, variance)
    if se == 0:
        p_value = 1.0 if estimate == 0 else 0.0
    else:
        p_value = float(2 * stats.norm.sf(abs(estimate) / se))
    return {
        "variance": variance,
        "standard_error": se,
        "critical_value": Z95,
        "critical_value_source": "normal quantile 1.959964",
        "lower": lower,
        "upper": upper,
        "reject": bool(abs(estimate) > Z95 * se),
        "p_value": p_value,
    }


@dataclass(frozen=True)
class ArmMeanDifference:
    """Statistic of totals: treated mean minus control mean, NaN where an arm count is zero."""

    @property
    def name(self) -> str:
        return "difference of arm means"

    def __call__(self, totals: pd.DataFrame) -> np.ndarray:
        yt, nt, yc, nc = (
            totals[c].to_numpy(dtype=float)
            for c in ("y_treated", "n_treated", "y_control", "n_control")
        )
        out = np.full(len(totals), np.nan)
        ok = (nt > 0) & (nc > 0)
        out[ok] = yt[ok] / nt[ok] - yc[ok] / nc[ok]
        return out


def _unit_jackknife(unit, y1, n1, y0, n0) -> float | None:
    """Delete-one-unit jackknife of the arm mean difference; None when it is not finite."""
    frame = pd.DataFrame(
        {"epoch_id": unit, "y_treated": y1, "n_treated": n1, "y_control": y0, "n_control": n0}
    )
    v = jackknife_variance(
        frame, "epoch_id", ArmMeanDifference(), estimand=_JACKKNIFE_ESTIMAND
    ).variance
    return v if math.isfinite(v) else None


def one_dependent_variance(u, xp=np) -> tuple:
    """V = sum(u**2) + 2 sum(u_e u_(e+1)) per row of u, and the count of results at or below 0.

    The identity V = Var(sum of terms) in expectation needs terms with zero mean that depend on
    at most two adjacent coins.
    """
    u = xp.asarray(u, dtype=xp.float64)
    v = xp.sum(u * u, axis=-1) + 2 * xp.sum(u[..., :-1] * u[..., 1:], axis=-1)
    n_bad = int(xp.sum(xp.astype(v <= 0, xp.int64)))
    return (float(v) if u.ndim == 1 else v), n_bad


def _require_clean(**arrays) -> None:
    """Raise unless every array is one-dimensional, finite and as long as the others."""
    values = {name: np.asarray(v) for name, v in arrays.items()}
    shapes = {name: v.shape for name, v in values.items()}
    if any(v.ndim != 1 for v in values.values()) or len(set(shapes.values())) > 1:
        raise ValueError(f"arguments must be one-dimensional and of equal length, got {shapes}")
    for name, v in values.items():
        n_bad = int((~np.isfinite(v)).sum())
        if n_bad:
            raise ValueError(f"argument '{name}' has {n_bad} non-finite values")


def _retained(epoch_position, washout) -> np.ndarray:
    return np.asarray(epoch_position) > washout


def _epoch_contributions(y, a, epoch_id, keep) -> np.ndarray:
    """u_e = (Y1_e - m1 N1_e) / N1 - (Y0_e - m0 N0_e) / N0, the epoch's share of the ratio."""
    y, a, epoch_id = np.asarray(y, float), np.asarray(a, float), np.asarray(epoch_id)
    m = int(epoch_id.max()) + 1
    w1, w0 = a * keep, (1 - a) * keep
    y1 = np.bincount(epoch_id, weights=y * w1, minlength=m)
    y0 = np.bincount(epoch_id, weights=y * w0, minlength=m)
    n1 = np.bincount(epoch_id, weights=w1, minlength=m)
    n0 = np.bincount(epoch_id, weights=w0, minlength=m)
    m1, m0 = y1.sum() / n1.sum(), y0.sum() / n0.sum()
    return (y1 - m1 * n1) / n1.sum() - (y0 - m0 * n0) / n0.sum()


def epoch_difference(
    y, a, epoch_id, epoch_position, *, washout=0, variance="jackknife", xp=np
) -> TimeBlockResult:
    """E-B (variance="jackknife") and E-C (variance="one_dependent") on the retained hours."""
    _require_clean(y=y, a=a, epoch_id=epoch_id, epoch_position=epoch_position)
    if variance not in ("jackknife", "one_dependent"):
        raise ValueError(f"variance must be 'jackknife' or 'one_dependent', got {variance!r}")
    y, a, epoch_id = np.asarray(y, float), np.asarray(a, float), np.asarray(epoch_id)
    keep = _retained(epoch_position, washout)
    n_epochs = int(epoch_id.max()) + 1
    if (np.bincount(epoch_id[keep], minlength=n_epochs) == 0).any():
        raise ValueError(f"washout {washout} leaves an epoch with no retained hour")
    jackknife = variance == "jackknife"
    base = {
        "estimator": "E-B" if jackknife else "E-C",
        "estimand": _JACKKNIFE_ESTIMAND,
        "variance_method": (
            "delete-one-epoch jackknife" if jackknife else "one-dependent epoch variance"
        ),
        "n_epochs": n_epochs,
        "n_hours": int(keep.sum()),
        "n_hours_dropped": int((~keep).sum()),
    }
    n1, n0 = float((a * keep).sum()), float(((1 - a) * keep).sum())
    if n1 == 0 or n0 == 0:
        return TimeBlockResult(**base, status="undefined", notes=("an arm has no retained hour",))
    estimate = float((y * a * keep).sum() / n1 - (y * (1 - a) * keep).sum() / n0)
    v_jack = _unit_jackknife(
        epoch_id[keep], (y * a)[keep], a[keep], (y * (1 - a))[keep], (1 - a)[keep]
    )
    if v_jack is None:
        return TimeBlockResult(
            **base,
            estimate=estimate,
            status="no_variance",
            notes=("leaving one epoch out empties an arm",),
        )
    if jackknife:
        return TimeBlockResult(**base, estimate=estimate, **_normal_fields(estimate, v_jack))
    v_dep, _ = one_dependent_variance(_epoch_contributions(y, a, epoch_id, keep))
    if v_dep > 0:
        return TimeBlockResult(**base, estimate=estimate, **_normal_fields(estimate, v_dep))
    base["variance_method"] = "delete-one-epoch jackknife (fallback)"
    return TimeBlockResult(
        **base,
        estimate=estimate,
        status="fallback",
        notes=("non-positive one-dependent variance; the jackknife value is used",),
        **_normal_fields(estimate, v_jack),
    )


def bartlett_long_run_sum(s, M, xp=np) -> float:  # noqa: N803
    """S_0 + 2 sum_{j=1..M-1} (1 - j / M) S_j with S_j = sum_t s_t s_(t-j)."""
    s = xp.asarray(s, dtype=xp.float64)
    n = int(s.shape[0])
    if isinstance(M, bool) or not isinstance(M, (int, np.integer)) or not 1 <= M <= n:
        raise ValueError(f"M must be an integer with 1 <= M <= {n}, got {M!r}")
    total = xp.sum(s * s)
    for j in range(1, M):
        total = total + 2 * (1 - j / M) * xp.sum(s[j:] * s[: n - j])
    return float(total)


def fixed_b_critical_value(b, level=0.975) -> tuple[float, str]:
    """The cubic fit of the Bartlett 97.5% point of the fixed-b distribution, with its source."""
    if level != 0.975:
        raise ValueError("only the 97.5% point (two-sided 95%) is offered")
    if not 0 < b <= 1:
        raise ValueError(f"b must lie in (0, 1], got {b}")
    c0, c1, c2, c3 = FIXED_B_COEFFICIENTS
    return c0 + c1 * b + c2 * b**2 + c3 * b**3, FIXED_B_SOURCE


def hac_difference(y, a, epoch_position, *, bandwidth, washout=0, xp=np) -> TimeBlockResult:
    """E-D: regression of y on a over the retained hours, Bartlett HAC variance, fixed-b value."""
    _require_clean(y=y, a=a, epoch_position=epoch_position)
    y, a = np.asarray(y, float), np.asarray(a, float)
    keep = _retained(epoch_position, washout)
    b = bandwidth / len(y)
    base = {
        "estimator": "E-D",
        "estimand": _JACKKNIFE_ESTIMAND,
        "variance_method": "Bartlett HAC, fixed-b critical value",
        "n_hours": int(keep.sum()),
        "n_hours_dropped": int((~keep).sum()),
        "b": b,
    }
    a_k, y_k = a[keep], y[keep]
    a_c = a_k - a_k.mean()
    ss = float((a_c * a_c).sum())
    if ss == 0:
        return TimeBlockResult(**base, status="undefined", notes=("the assignment is constant",))
    slope = float((a_c * y_k).sum() / ss)
    resid = y_k - (y_k.mean() - slope * a_k.mean()) - slope * a_k
    score = np.zeros(len(y))
    score[keep] = a_c * resid
    variance = bartlett_long_run_sum(xp.asarray(score), bandwidth, xp=xp) / ss**2
    cv, source = fixed_b_critical_value(b)
    notes = ()
    if b < _GRID_START:
        notes = (
            f"b below {_GRID_START}, the smallest b of the grid the polynomial was fitted on; "
            "the value is an extrapolation",
        )
    se = math.sqrt(variance)
    return TimeBlockResult(
        **base,
        estimate=slope,
        variance=variance,
        standard_error=se,
        critical_value=cv,
        critical_value_source=source,
        lower=slope - cv * se,
        upper=slope + cv * se,
        reject=bool(abs(slope) > cv * se),
        notes=notes,
    )


def _window_probabilities(epoch_id, k, p) -> np.ndarray:
    """p ** n_t with n_t the distinct epochs among hours t - k to t; NaN for hours 1 to k."""
    epoch_id = np.asarray(epoch_id)
    if not np.isin(np.diff(epoch_id), (0, 1)).all():
        raise ValueError("epoch_id must be non-decreasing in steps of 0 or 1")
    out = np.full(len(epoch_id), np.nan)
    out[k:] = p ** (epoch_id[k:] - epoch_id[:-k] + 1)
    return out


def _check_design(resolution, k, L, p) -> None:  # noqa: N803
    if not 0 < p < 1:
        raise ValueError(f"p must lie strictly between 0 and 1, got {p}")
    if resolution not in ("hour", "period"):
        raise ValueError(f"resolution must be 'hour' or 'period', got {resolution!r}")
    if resolution == "period" and (L is None or k > L):
        raise ValueError(
            "period resolution needs L and k <= L: the Case 03 design specification limits "
            "E-E-period to one period of carryover"
        )


def _ht_estimates(y, a_rows, epoch_id, *, k, resolution, L, p, xp=np):  # noqa: N803
    """Horvitz-Thompson estimate per row of a 2-D assignment array, hour or period resolution."""
    y = xp.asarray(y, dtype=xp.float64)
    a_rows = xp.astype(xp.asarray(a_rows), xp.float64)
    epoch_id = np.asarray(epoch_id)
    if resolution == "period":
        y = xp.mean(xp.reshape(y, (-1, L)), axis=1)
        a_rows, epoch_id, k = a_rows[:, ::L], epoch_id[::L], 1
    n = int(y.shape[0])
    wsum = a_rows[:, : n - k]
    for j in range(1, k + 1):
        wsum = wsum + a_rows[:, j : n - k + j]
    w1 = xp.astype(wsum == k + 1, xp.float64)
    w0 = xp.astype(wsum == 0, xp.float64)
    p1 = xp.asarray(_window_probabilities(epoch_id, k, p)[k:])
    p0 = xp.asarray(_window_probabilities(epoch_id, k, 1 - p)[k:])
    return xp.sum(y[k:] * (w1 / p1 - w0 / p0), axis=1) / (n - k)


def _design_epoch_ids(T, L) -> np.ndarray:  # noqa: N803
    """``epoch_id`` of ``switchback_load.epoch_layout``: first and last epochs 2L hours."""
    return np.minimum(np.maximum(np.arange(T) // L - 1, 0), T // L - 3)


def _variance_bound(u, w, m) -> float:
    """sigma_U^2 of the Case 03 design specification (the bound's unbiased estimator)."""
    n = len(u) // m
    sums = np.asarray(u, float)[m : n * m].reshape(n - 1, m).sum(axis=1)
    c = np.arange(1, n - 2)
    same = np.asarray(w)[c * m] == np.asarray(w)[(c + 1) * m]
    total = 8 * sums[0] ** 2 + np.sum(32 * sums[c] ** 2 * same) + 8 * sums[n - 2] ** 2
    return float(total / (len(u) - m) ** 2)


def lag_p_effect(
    y,
    a,
    epoch_id,
    *,
    k,
    resolution,
    L=None,  # noqa: N803
    p=0.5,
    xp=np,
) -> TimeBlockResult:
    """E-E-hour and E-E-period: Horvitz-Thompson estimate and, where the design has one, a bound."""
    _require_clean(y=y, a=a, epoch_id=epoch_id)
    _check_design(resolution, k, L, p)
    y, a, epoch_id = np.asarray(y, float), np.asarray(a, float), np.asarray(epoch_id)
    period = resolution == "period"
    if period and len(y) % L:
        raise ValueError(f"T={len(y)} is not a multiple of L={L}")
    estimate = float(
        _ht_estimates(y, a[None, :], epoch_id, k=k, resolution=resolution, L=L, p=p, xp=xp)[0]
    )
    base = {
        "estimator": "E-E-period" if period else "E-E-hour",
        "estimand": "tau_p",
        "variance_method": "design-based variance bound",
        "estimate": estimate,
        "n_epochs": int(epoch_id.max()) + 1,
        "n_hours": len(y) - (L if period else k),
        "n_hours_dropped": L if period else k,
    }
    if period:
        unit, w, m = y.reshape(-1, L).mean(axis=1), a[::L], 1
    else:
        unit, w, m = y, a, k
    note = None
    if p != 0.5:
        note = "the variance bound is stated for p = 0.5"
    elif not period and L != k:
        note = "the variance bound is stated at hour resolution only when L = k"
    elif len(unit) % m or len(unit) // m < 4:
        note = "the variance bound needs T / m to be an integer of at least 4"
    elif not np.array_equal(epoch_id, _design_epoch_ids(len(y), L)):
        note = (
            "the variance bound is stated for the design epoch schedule; "
            "epoch_id does not follow it"
        )
    if note is not None:
        return TimeBlockResult(**base, notes=(note,))
    sigma2 = _variance_bound(unit, w, m)
    if sigma2 == 0:
        return TimeBlockResult(**base, status="no_variance", notes=("the bound is zero",))
    bound = _normal_fields(estimate, sigma2)
    bound["reject"] = bound["p_value"] < 0.05
    return TimeBlockResult(**base, **bound)


def ht_exact_test(
    y,
    epoch_id,
    *,
    k,
    resolution,
    L,  # noqa: N803
    observed_abs,
    seed_sequence,
    R=999,  # noqa: N803
    p=0.5,
    xp=np,
) -> tuple[float, int]:
    """Randomisation p-value of |estimate| under R fresh epoch assignments (sharp null)."""
    _require_clean(y=y, epoch_id=epoch_id)
    _check_design(resolution, k, L, p)
    if not math.isfinite(float(observed_abs)):
        raise ValueError(f"observed_abs must be finite, got {observed_abs}")
    epoch_id = np.asarray(epoch_id)
    n_epochs = int(epoch_id.max()) + 1
    coins = np.random.default_rng(seed_sequence).random((R, n_epochs)) < p
    rows = xp.take(xp.asarray(coins), xp.asarray(epoch_id), axis=1)
    est = _ht_estimates(y, rows, epoch_id, k=k, resolution=resolution, L=L, p=p, xp=xp)
    count = int(xp.sum(xp.astype(xp.abs(est) >= observed_abs, xp.int64)))
    return (1 + count) / (1 + R), R


def _window_sums(a, k) -> np.ndarray:
    """Treated hours among hours t - k to t, for t = k..T-1 (0-based)."""
    n = len(a)
    return sum(a[j : n - k + j] for j in range(k + 1))


def _hajek_groups(y, a, epoch_id, epoch_position, k):
    wsum = _window_sums(a, k)
    yk, ek = y[k:], epoch_id[k:]
    return yk[wsum == k + 1], ek[wsum == k + 1], yk[wsum == 0], ek[wsum == 0]


def _epoch_starts(epoch_position, a, k):
    """Starts of epochs after the first and the treated count of the k hours before each.

    Assignments before hour 1 count as control, as in the simulated intervention.
    """
    starts = np.flatnonzero(np.asarray(epoch_position) == 1)[1:]
    cs = np.concatenate(([0], np.cumsum(np.concatenate((np.zeros(k), a)))))
    return starts, cs[starts + k] - cs[starts]


def _switch_on_groups(y, a, epoch_id, epoch_position, k):
    starts, before = _epoch_starts(epoch_position, a, k)
    q = starts[before == 0]
    treated = a[q] == 1
    return y[q][treated], epoch_id[q][treated], y[q][~treated], epoch_id[q][~treated]


def _exit_groups(y, a, epoch_id, epoch_position, k):
    if k > np.bincount(epoch_id).min():
        raise ValueError(f"k={k} exceeds the shortest epoch; the exit contrast needs k <= L")
    starts, before = _epoch_starts(epoch_position, a, k)
    ctrl = a[starts] == 0
    v = y[starts[:, None] + np.arange(k)].mean(axis=1)
    exit_, stay = ctrl & (before == k), ctrl & (before == 0)
    return v[exit_], epoch_id[starts][exit_], v[stay], epoch_id[starts][stay]


_GROUPS = {"hajek": _hajek_groups, "switch_on": _switch_on_groups, "exit": _exit_groups}
_ALLOWED = {
    "hajek": ("E-F", "tau_p", ("welch", "one_dependent")),
    "switch_on": ("E-G", "tau_0", ("welch", "jackknife")),
    "exit": ("E-H", "tau_1", ("one_dependent", "welch")),
}


def exposure_contrast(
    y, a, epoch_id, epoch_position, *, k, contrast, variance, xp=np
) -> TimeBlockResult:
    """E-F ("hajek"), E-G ("switch_on") and E-H ("exit") with their allowed variance forms."""
    _require_clean(y=y, a=a, epoch_id=epoch_id, epoch_position=epoch_position)
    if contrast not in _ALLOWED or variance not in _ALLOWED[contrast][2]:
        raise ValueError(f"contrast {contrast!r} does not allow variance {variance!r}")
    name, estimand, _ = _ALLOWED[contrast]
    y, a, epoch_id = np.asarray(y, float), np.asarray(a, float), np.asarray(epoch_id)
    v1, e1, v0, e0 = _GROUPS[contrast](y, a, epoch_id, epoch_position, k)
    if variance == "one_dependent" and k > np.bincount(epoch_id).min():
        raise ValueError(f"k={k} exceeds the shortest epoch; this variance needs k <= L")
    n_epochs = int(epoch_id.max()) + 1
    method = {
        "welch": "Welch",
        "jackknife": "delete-one-epoch jackknife",
        "one_dependent": "one-dependent epoch variance",
    }[variance]
    base = {
        "estimator": name,
        "estimand": estimand,
        "variance_method": method,
        "n_epochs": n_epochs,
        "n_hours": len(v1) + len(v0),
        "n_qualifying": (len(v1), len(v0)),
    }
    if min(len(v1), len(v0)) < 2:
        return TimeBlockResult(**base, status="undefined", notes=("a group has fewer than 2",))
    estimate = float(v1.mean() - v0.mean())
    welch = (
        difference_in_means(
            v1, v0, estimand=estimand, analysis_unit="epoch", lift=False
        ).standard_error
        ** 2
    )
    if variance == "welch":
        return TimeBlockResult(**base, estimate=estimate, **_normal_fields(estimate, welch))
    if variance == "jackknife":
        one, zero = np.ones(len(v1)), np.zeros(len(v1))
        v = _unit_jackknife(
            np.concatenate((e1, e0)),
            np.concatenate((v1, np.zeros(len(v0)))),
            np.concatenate((one, np.zeros(len(v0)))),
            np.concatenate((zero, v0)),
            np.concatenate((zero, np.ones(len(v0)))),
        )
        if v is None:
            return TimeBlockResult(
                **base, estimate=estimate, status="no_variance", notes=("an arm empties",)
            )
        return TimeBlockResult(**base, estimate=estimate, **_normal_fields(estimate, v))
    u = np.bincount(e1, weights=v1 - v1.mean(), minlength=n_epochs) / len(v1)
    u = u - np.bincount(e0, weights=v0 - v0.mean(), minlength=n_epochs) / len(v0)
    v, _ = one_dependent_variance(u)
    if v > 0:
        return TimeBlockResult(**base, estimate=estimate, **_normal_fields(estimate, v))
    if contrast == "hajek":
        notes = ("non-positive one-dependent variance",)
        return TimeBlockResult(**base, estimate=estimate, status="no_variance", notes=notes)
    base["variance_method"] = "Welch (fallback)"
    return TimeBlockResult(
        **base,
        estimate=estimate,
        status="fallback",
        notes=("non-positive one-dependent variance; the Welch value is used",),
        **_normal_fields(estimate, welch),
    )


def ship_rule(lower, upper, floor=SHIP_FLOOR, *, direction="reduction") -> str:
    """Return ship, hold or continue from an interval and a floor.

    With ``direction="reduction"`` (a fall is the benefit): ship when the upper bound is at or
    below the floor, hold when the lower bound is above it. With ``"benefit"`` (a rise is the
    benefit): ship when the lower bound is at or above the floor, hold when the upper bound is
    below it. Otherwise continue.
    """
    if direction == "benefit":
        if lower >= floor:
            return "ship"
        return "hold" if upper < floor else "continue"
    if direction != "reduction":
        raise ValueError("direction must be 'reduction' or 'benefit'")
    if upper <= floor:
        return "ship"
    return "hold" if lower > floor else "continue"


def bonferroni_rectangle(result_tau_0, result_tau_1, level=0.95) -> dict:
    """Intervals for (tau_0, tau_1) at level 1 - (1 - level) / 2 each, 97.5% at the default."""
    each = 1 - (1 - level) / 2
    out = {"level_each": each}
    for key, r in (("tau_0", result_tau_0), ("tau_1", result_tau_1)):
        if r.estimate is None or r.variance is None:
            raise ValueError(f"the {key} result has no estimate and variance")
        out[key] = normal_interval(r.estimate, r.variance, each)
    return out


def rectangle_covers(rectangle, tau_0, tau_1) -> bool:
    lo0, hi0 = rectangle["tau_0"]
    lo1, hi1 = rectangle["tau_1"]
    return bool(lo0 <= tau_0 <= hi0 and lo1 <= tau_1 <= hi1)
