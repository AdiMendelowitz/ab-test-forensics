"""Run the Case 04 operating-characteristic grid on the daily panel. All data are simulated.

The module follows the pre-registered Case 04 specification. It writes each estimand's truth
before any replicate, evaluates the four estimators on common panels, reports every rate with its
Monte Carlo standard error and the fits it excludes, and scores the pre-registered bands. Each
unit (one cell) is cached on disk, so an interrupted run resumes.
"""

from __future__ import annotations

import dataclasses
import hashlib
import inspect
import json
import math
import os
import platform
import sys
import time
import tracemalloc
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

from abforensics.inference import daily_trend as dt
from abforensics.inference import time_block as tb
from abforensics.simulation import daily_panel as dp
from abforensics.simulation.oc_case03 import _versions, _write_csv, _write_json
from abforensics.simulation.operating_characteristics import _mean, _rate, default_jobs

CASE_FOLDER = "04_effect_that_changed_every_day"
PILOT_REPLICATES = 8
PILOT_SEED = 12345
DAILY_REPLICATES = 20
# analytic OLS rejection rates of b1 = 0 and b0 = 0 in the baseline A/A cell
R1 = 0.241275
R0 = 0.658591
P3_BAND = (0.93, 0.97)
PLAN_BAND = (0.15, 0.35)
ESTIMANDS = ("b0", "b1", "l8")
DAY_COLUMNS = [f"d{t}" for t in range(1, dt.DAYS + 1)]
ROW_COLUMNS = (
    "replicate estimator estimand estimate variance lower upper covers reject status warnings "
    "ellipse rectangle branch p_value"
).split() + DAY_COLUMNS
COLUMNS = {
    "oc_truths.csv": "unit estimand truth",
    "oc_cells.csv": "unit estimator estimand measure B n_defined value mc_se ci_low ci_high "
    "rejection_kind nominal distance_from_nominal_se flag_3se band_id band_low band_high "
    "band_class band_distance_se",
    "oc_counts.csv": "unit estimator estimand attempted defined nonfinite error failed "
    "excluded_share",
    "oc_paired.csv": "unit estimand measure n_pairs n_excluded only_b only_c difference "
    "paired_mc_se",
    "oc_scores.csv": "id unit estimator estimand measure value band_low band_high result "
    "band_class band_distance_se",
    "oc_daily_contrasts.csv": "replicate day d",
    "oc_daily_cov.csv": "s t empirical analytic",
}


@dataclass(frozen=True)
class Design:
    seed_case: int
    base: dp.DailyPanelConfig
    oc_seed: int
    replicates: int
    e_d_replicates: int
    relabellings: int
    flag_mc_se: float
    wall_ceiling_seconds: float
    effect_sizes: tuple
    log_sd: float
    phi: tuple
    weekly_amplitude: tuple
    sigma_h2: tuple
    sweep_users: tuple


@dataclass(frozen=True)
class Unit:
    name: str
    config: dp.DailyPanelConfig
    shape: str
    size: float
    estimators: tuple


FIXED = {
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


def _require(given, fixed, name: str) -> None:
    """Refuse any value or key that differs from the pre-registered design."""
    if isinstance(fixed, dict):
        if not isinstance(given, dict):
            raise ValueError(f"{name} must be a mapping")
        for key in sorted(set(fixed) | set(given)):
            path = f"{name}.{key}" if name else key
            if key not in given or key not in fixed:
                raise ValueError(f"{path} is {'missing' if key in fixed else 'not a known key'}")
            _require(given[key], fixed[key], path)
    elif given != fixed:
        raise ValueError(f"{name} must be {fixed!r}; got {given!r}")


def load_design(config: dict) -> Design:
    _require(config, FIXED, "")
    oc = {k: tuple(v) if isinstance(v, list) else v for k, v in
          config["operating_characteristics"].items()}  # fmt: skip
    seed = oc.pop("seed")
    return Design(
        seed_case=config["seed"], base=dp.DailyPanelConfig(**config["panel"]), oc_seed=seed, **oc
    )


def catalogue(design: Design) -> list:
    """Every cell of the grid, one cache unit each, in the order of the tables."""
    base, every = design.base, ("E-A", "E-B", "E-C", "E-D")

    def cell(name, shape="null", size=0.0, estimators=every, **changes):
        config = dataclasses.replace(base, **changes)
        return Unit(name, config, shape, size, estimators)

    units = [cell("aa")]
    units += [
        cell(dp.effect_name(shape, size), shape, size)
        for shape in dp.EFFECT_SHAPES
        for size in design.effect_sizes
    ]
    units += [cell(f"aa_phi_{v}", phi=v) for v in design.phi]
    units += [cell(f"aa_amp_{v}", weekly_amplitude=v) for v in design.weekly_amplitude]
    units += [cell(f"armday_{v}", sigma_h2=v) for v in design.sigma_h2]
    units.append(cell("userweekday", tau2=2.0 * base.sigma_e2, phi=0.0))
    for prefix, extra in (("sweep", {}), ("heavy", {"log_sd": design.log_sd})):
        for n in design.sweep_users:
            if prefix == "sweep" and n == base.users:
                continue  # the sweep point at the baseline count is the E-B rows of aa
            jackknives = ("E-B", "E-C") if n >= 500 else ("E-B",)
            units.append(cell(f"{prefix}_n{n}", estimators=jackknives, users=n, **extra))
    return units


def panel_sequence(seed: int, r: int) -> np.random.SeedSequence:
    """The panel of replicate r, the same for every cell."""
    return np.random.SeedSequence(seed, spawn_key=(r,))


def relabelling_sequence(seed: int, r: int | None = None) -> np.random.SeedSequence:
    """E-D's relabellings; (r, 0) to (r, 4) are the generator's children, so the key is 100."""
    return np.random.SeedSequence(seed, spawn_key=(100,) if r is None else (r, 100))


def _row(estimator, estimand, **values) -> dict:
    empty = dict.fromkeys(ROW_COLUMNS, math.nan)
    empty.update(warnings="", branch="", status="ok", estimator=estimator, estimand=estimand)
    return empty | values


def _interval_rows(name, fit, truth) -> list:
    rows, warnings = [], "; ".join(fit.warnings)
    for key in ESTIMANDS:
        f = getattr(fit, key)
        values = dict(estimate=f.estimate, variance=f.variance, lower=f.lower, upper=f.upper)
        if not all(math.isfinite(v) for v in values.values()):
            rows.append(_row(name, key, status="nonfinite", warnings=warnings, **values))
            continue
        values["covers"] = float(f.lower <= truth[key] <= f.upper)
        values["reject"] = float(f.lower > 0 or f.upper < 0)
        if name == "E-B" and key == "l8":
            values["branch"] = tb.ship_rule(f.lower, f.upper, 0.0, direction="benefit")
        rows.append(_row(name, key, warnings=warnings, **values))
    theta = np.array([fit.b0.estimate, fit.b1.estimate])
    cov = fit.joint_covariance
    try:
        if not (np.isfinite(theta).all() and np.isfinite(cov).all()):
            return [*rows, _row(name, "joint", status="nonfinite", warnings=warnings)]
        diff = theta - (truth["b0"], truth["b1"])
        ellipse = diff @ np.linalg.solve(cov, diff) <= fit.joint_q
        rectangle = tb.rectangle_covers(
            tb.bonferroni_rectangle(fit.b0, fit.b1), truth["b0"], truth["b1"]
        )
    except (ValueError, np.linalg.LinAlgError) as exc:
        message = f"{type(exc).__name__}: {exc}"
        return [*rows, _row(name, "joint", status="error", warnings=message)]
    values = dict(ellipse=float(ellipse), rectangle=float(rectangle), warnings=warnings)
    return [*rows, _row(name, "joint", **values)]


def evaluate_frame(frame, truth, estimators, relabel, relabellings) -> list:
    """One row per estimator and estimand on one panel; a failure is recorded, never dropped."""
    fits = {
        "E-A": lambda: dt.daily_trend_ols(frame),
        "E-B": lambda: dt.daily_trend_jackknife(frame, "user_id"),
        "E-C": lambda: dt.daily_trend_jackknife(frame, "bucket"),
        "E-D": lambda: dt.monotone_trend_test(frame, relabellings, relabel),
    }
    rows = []
    for name in estimators:
        keys = ("none",) if name == "E-D" else (*ESTIMANDS, "joint")
        try:
            fit = fits[name]()
        except (ValueError, np.linalg.LinAlgError) as exc:
            message = f"{type(exc).__name__}: {exc}"
            rows += [_row(name, key, status="error", warnings=message) for key in keys]
            continue
        if name != "E-D":
            rows += _interval_rows(name, fit, truth)
        elif math.isfinite(fit.p_value):
            reject = float(fit.p_value <= 0.05)
            rows.append(_row(name, "none", p_value=fit.p_value, reject=reject))
        else:
            rows.append(_row(name, "none", status="nonfinite"))
    return rows


def evaluate_replicate(unit: Unit, r: int, design: Design) -> list:
    estimators = [e for e in unit.estimators if e != "E-D" or r < design.e_d_replicates]
    frame = dp.simulate_daily_panel(
        unit.config,
        panel_sequence(design.oc_seed, r),
        delta=dp.true_effect(unit.shape, unit.size),
    )
    rows = evaluate_frame(
        frame,
        dp.truth_of(unit.shape, unit.size),
        estimators,
        relabelling_sequence(design.oc_seed, r),
        design.relabellings,
    )
    y = frame["y"].to_numpy().reshape(-1, dt.DAYS)
    a = frame["a"].to_numpy()[:: dt.DAYS]
    daily = dict(zip(DAY_COLUMNS, y[a == 1].mean(axis=0) - y[a == 0].mean(axis=0), strict=True))
    for row in rows:
        row["replicate"] = r
        if row["estimator"] == "E-B" and row["estimand"] == "b0":
            row.update(daily)
    return rows


def _evaluate_task(task) -> list:
    return evaluate_replicate(*task)


def _map(executor, tasks, chunksize):
    if executor is None:
        return map(_evaluate_task, tasks)
    return executor.map(_evaluate_task, tasks, chunksize=chunksize)


def score(value, ci_low, ci_high, low, high, se) -> tuple:
    """(hit or miss, band class, distance to the nearest edge in SE, positive inside).

    Band ends count as inside. ``high`` None marks a strict lower bound with no upper bound.
    """
    if not math.isfinite(value):
        return "miss", "undefined", math.nan
    if high is None:
        hit = value > low
        inside, outside = ci_low > low, ci_high < low
        distance = value - low
    else:
        hit = low <= value <= high
        inside, outside = low <= ci_low and ci_high <= high, ci_high < low or ci_low > high
        distance = min(value - low, high - value) if hit else -max(low - value, value - high)
    band_class = "inside" if inside else "outside" if outside else "across"
    return "hit" if hit else "miss", band_class, distance / se


def _sharp_null(unit: Unit) -> bool:
    return unit.shape == "null" and unit.config.sigma_h2 == 0 and "E-D" in unit.estimators


def _bands(b: int, b_d: int, sharp_null: list) -> list:
    """(id, unit, estimator, estimand, measure, low, high, se) of every pre-registered band."""
    se3, se4 = math.sqrt(0.0475 / b), math.sqrt(0.0475 / b_d)
    p4 = (0.05 - 3 * se4, 0.05 + 3 * se4)
    out = []
    for band_id, key, r in (("P2a", "b1", R1), ("P2b", "b0", R0)):
        se = math.sqrt(r * (1 - r) / b)
        out.append((band_id, "aa", "E-A", key, "rejection", r - 3 * se, r + 3 * se, se))
        if band_id == "P2a":
            out.append(("P2a_plan", "aa", "E-A", key, "rejection", *PLAN_BAND, se))
    out += [("P3", "aa", "E-B", k, "coverage", *P3_BAND, se3) for k in ESTIMANDS]
    out.append(("P3", "aa", "E-B", "joint", "ellipse", *P3_BAND, se3))
    out += [("P4", name, "E-D", "none", "rejection", *p4, se4) for name in sharp_null]
    for band_id, unit, bounds in (
        ("P5", dp.effect_name("constant", 0.2), p4),
        ("P6", dp.effect_name("ushape", 0.2), (p4[1], None)),
    ):
        out.append((band_id, unit, "E-B", "b1", "coverage", *P3_BAND, se3))
        out.append((band_id, unit, "E-D", "none", "rejection", *bounds, se4))
    return out


def score_table(cells: list, b: int, b_d: int, sharp_null: list) -> list:
    """One row per prediction and cell present, then P4 as a whole when every cell is present."""
    found = {(c["unit"], c["estimator"], c["estimand"], c["measure"]): c for c in cells}
    rows = []
    for band_id, unit, estimator, estimand, measure, low, high, se in _bands(b, b_d, sharp_null):
        cell = found.get((unit, estimator, estimand, measure))
        if cell is None:
            continue
        result, band_class, distance = score(
            cell["value"], cell["ci_low"], cell["ci_high"], low, high, se
        )
        rows.append(
            dict(
                id=band_id,
                unit=unit,
                estimator=estimator,
                estimand=estimand,
                measure=measure,
                value=cell["value"],
                band_low=low,
                band_high=math.nan if high is None else high,
                result=result,
                band_class=band_class,
                band_distance_se=distance,
            )  # fmt: skip
        )
    p4 = [r for r in rows if r["id"] == "P4"]
    if sharp_null and len(p4) == len(sharp_null):
        hit = all(r["result"] == "hit" for r in p4)
        rows.append(
            dict(
                id="P4",
                unit="all",
                estimator="E-D",
                estimand="none",
                measure="rejection",
                result="hit" if hit else "miss",
            )  # fmt: skip
        )
    return rows


def summarise_unit(unit: Unit, frame: pd.DataFrame, truth: dict, design: Design) -> tuple:
    """(cells, counts, paired) of one unit's replicate rows."""
    cells, counts, paired, defined = [], [], [], {}
    constant = np.ptp(dp.true_effect(unit.shape, unit.size)) == 0

    def add(estimator, estimand, measure, n, b, stats_, nominal=math.nan, kind=""):
        value, se = stats_[""], stats_.get("_mc_se", math.nan)
        distance = math.nan
        if math.isfinite(nominal) and math.isfinite(value):
            scale = se if measure == "bias" else math.sqrt(nominal * (1 - nominal) / n)
            distance = (value - nominal) / scale if scale > 0 else math.nan
        flag = None if math.isnan(distance) else bool(abs(distance) > design.flag_mc_se)
        cells.append(
            dict(
                unit=unit.name,
                estimator=estimator,
                estimand=estimand,
                measure=measure,
                B=b,
                n_defined=n,
                value=value,
                mc_se=se,
                ci_low=stats_.get("_ci_low", math.nan),
                ci_high=stats_.get("_ci_high", math.nan),
                rejection_kind=kind,
                nominal=nominal,
                distance_from_nominal_se=distance,
                flag_3se=flag,
                band_class="no_band",
            )  # fmt: skip
        )

    for estimator in unit.estimators:
        b = min(design.e_d_replicates, design.replicates) if estimator == "E-D" else None
        b = design.replicates if b is None else b
        for estimand in ("none",) if estimator == "E-D" else (*ESTIMANDS, "joint"):
            g = frame[(frame["estimator"] == estimator) & (frame["estimand"] == estimand)]
            if len(g) != b or g["replicate"].nunique() != b:
                raise ValueError(
                    f"{unit.name} {estimator} {estimand}: {len(g)} rows where {b} were scheduled"
                )
            ok = g[g["status"] == "ok"]
            status = g["status"].value_counts()
            n, failed = len(ok), b - len(ok)
            defined[estimator, estimand] = ok.set_index("replicate")
            nonfinite, error = int(status.get("nonfinite", 0)), int(status.get("error", 0))
            assert b == n + failed and failed == nonfinite + error
            counts.append(
                dict(
                    unit=unit.name,
                    estimator=estimator,
                    estimand=estimand,
                    attempted=b,
                    defined=n,
                    nonfinite=nonfinite,
                    error=error,
                    failed=failed,
                    excluded_share=failed / b,
                )  # fmt: skip
            )
            where = (estimator, estimand)
            if estimator == "E-D":
                kind = "type_i" if constant else "power"
                nominal = 0.05 if constant else math.nan
                add(*where, "rejection", n, b, _rate(ok["reject"] == 1), nominal, kind)
            elif estimand == "joint":
                for measure in ("ellipse", "rectangle"):
                    add(*where, measure, n, b, _rate(ok[measure] == 1), 0.95)
            else:
                null = truth[estimand] == 0
                add(*where, "coverage", n, b, _rate(ok["covers"] == 1), 0.95)
                nominal = 0.05 if null else math.nan
                if unit.name == "aa" and estimator == "E-A":
                    # analytic only at the baseline; other settings have no value in code
                    nominal = {"b0": R0, "b1": R1}.get(estimand, nominal)
                kind = "type_i" if null else "power"
                add(*where, "rejection", n, b, _rate(ok["reject"] == 1), nominal, kind)
                if estimand == "b1":  # which way a rejected trend points; same denominator
                    kind = "type_i" if null else "power"
                    add(*where, "rejection_up", n, b, _rate(ok["lower"] > 0), kind=kind)
                    add(*where, "rejection_down", n, b, _rate(ok["upper"] < 0), kind=kind)
                add(*where, "bias", n, b, _mean(ok["estimate"] - truth[estimand]), 0.0)
                add(*where, "half_width", n, b, _mean((ok["upper"] - ok["lower"]) / 2))
                if estimator == "E-B" and estimand == "l8":
                    for branch in ("ship", "hold", "continue"):
                        add(*where, branch, n, b, _rate(ok["branch"] == branch))

    if "E-B" in unit.estimators and "E-C" in unit.estimators:
        for estimand in (*ESTIMANDS, "joint"):
            b_rows, c_rows = defined["E-B", estimand], defined["E-C", estimand]
            both = b_rows.index.intersection(c_rows.index)
            measures = ("ellipse", "rectangle") if estimand == "joint" else (
                "coverage", "rejection", "half_width")  # fmt: skip
            for measure in measures:
                column = {"coverage": "covers", "rejection": "reject"}.get(measure, measure)
                if measure == "half_width":
                    x, y = ((r.loc[both, "upper"] - r.loc[both, "lower"]) / 2
                            for r in (b_rows, c_rows))  # fmt: skip
                    only = (math.nan, math.nan)
                else:
                    x, y = b_rows.loc[both, column], c_rows.loc[both, column]
                    only = (int(((x == 1) & (y == 0)).sum()), int(((x == 0) & (y == 1)).sum()))
                difference = _mean(x - y)
                paired.append(
                    dict(
                        unit=unit.name,
                        estimand=estimand,
                        measure=measure,
                        n_pairs=len(both),
                        n_excluded=design.replicates - len(both),
                        only_b=only[0],
                        only_c=only[1],
                        difference=difference[""],
                        paired_mc_se=difference["_mc_se"],
                    )  # fmt: skip
                )
    return cells, counts, paired


def analytic_cov(config: dp.DailyPanelConfig) -> np.ndarray:
    """Covariance of the 14 daily contrasts in the baseline: K (su2 + se2 phi^|s - t|)."""
    t = np.arange(dt.DAYS)
    k = 4 / config.users
    return k * (config.sigma_u2 + config.sigma_e2 * config.phi ** np.abs(t[:, None] - t[None, :]))


def _daily_tables(frame: pd.DataFrame | None, config) -> tuple:
    if frame is None:
        return tuple(
            pd.DataFrame(columns=COLUMNS[name].split())
            for name in ("oc_daily_contrasts.csv", "oc_daily_cov.csv")
        )
    rows = frame[(frame["estimator"] == "E-B") & (frame["estimand"] == "b0")]
    rows = rows.sort_values("replicate")
    d = rows[DAY_COLUMNS].to_numpy(dtype=float)
    d = d[np.isfinite(d).all(axis=1)]
    days = np.arange(1, dt.DAYS + 1)
    first = d[:DAILY_REPLICATES]
    contrasts = pd.DataFrame(
        {
            "replicate": np.repeat(np.arange(len(first)), dt.DAYS),
            "day": np.tile(days, len(first)),
            "d": first.ravel(),
        }
    )
    cov = pd.DataFrame(
        {
            "s": np.repeat(days, dt.DAYS),
            "t": np.tile(days, dt.DAYS),
            "empirical": np.cov(d, rowvar=False, ddof=1).ravel(),
            "analytic": analytic_cov(config).ravel(),
        }
    )
    return contrasts, cov


def _jackknife_min_users(cells: list, design: Design):
    """The smallest sweep count from which upward E-B coverage stays inside 93 to 97%."""
    found = {(c["unit"], c["estimand"], c["measure"]): c["value"]
             for c in cells if c["estimator"] == "E-B"}  # fmt: skip
    wanted = [(k, "coverage") for k in ESTIMANDS] + [("joint", "ellipse")]
    threshold = None
    for n in sorted(set(design.sweep_users) | {design.base.users}, reverse=True):
        unit = "aa" if n == design.base.users else f"sweep_n{n}"
        values = [found.get((unit, *key), math.nan) for key in wanted]
        if not all(P3_BAND[0] <= v <= P3_BAND[1] for v in values):
            break
        threshold = n
    return threshold


def code_fingerprint() -> str:
    """SHA-256 of the LF-normalised sources whose behaviour determines a replicate's rows."""
    from abforensics.inference import means, resampling

    h = hashlib.sha256()
    for module in (sys.modules[__name__], dp, dt, tb, means, resampling):
        h.update(inspect.getsource(module).replace("\r\n", "\n").encode("utf-8"))
    return h.hexdigest()


def timing(design: Design, units: list, jobs: int, executor) -> dict:
    """Wall seconds of one small batch per user count, on a seed that is not the record's.

    The estimates are thrown away. A first batch is not timed, so that workers are warm.
    """
    by_users: dict = {}
    for unit in units:
        entry = by_users.setdefault(unit.config.users, set())
        entry.update(unit.estimators)

    def batch(users, estimators):
        unit = Unit(f"n{users}", dataclasses.replace(design.base, users=users), "null", 0.0,
                    estimators)  # fmt: skip
        only = dataclasses.replace(design, oc_seed=PILOT_SEED, e_d_replicates=PILOT_REPLICATES)
        start = time.perf_counter()
        list(_map(executor, [(unit, r, only) for r in range(PILOT_REPLICATES)], 1))
        return time.perf_counter() - start

    if by_users:
        batch(min(by_users), ("E-B",))
    seconds = {}
    for users, estimators in sorted(by_users.items()):
        intervals = tuple(sorted(estimators - {"E-D"}))
        seconds[f"n{users}"] = batch(users, intervals)
        if "E-D" in estimators:
            seconds[f"e_d_n{users}"] = batch(users, ("E-D",))
    return seconds


def project(design: Design, units: list, seconds: dict) -> float:
    """Wall seconds of the units; each batch already ran on every worker."""
    total = 0.0
    for unit in units:
        n = unit.config.users
        total += design.replicates * seconds[f"n{n}"] / PILOT_REPLICATES
        if "E-D" in unit.estimators:
            b_d = min(design.e_d_replicates, design.replicates)
            total += b_d * seconds[f"e_d_n{n}"] / PILOT_REPLICATES
    return total


def pilot(design: Design, jobs: int) -> int:
    """Print the timing projection of the full run. No rate or estimate, and no file."""
    units = catalogue(design)
    executor = ProcessPoolExecutor(max_workers=jobs) if jobs > 1 else None
    try:
        seconds = timing(design, units, jobs, executor)
    finally:
        if executor is not None:
            executor.shutdown()
    print(f"case04 pilot: jobs={jobs} replicates per batch={PILOT_REPLICATES}")
    for part, wall in seconds.items():
        print(
            f"batch {part}: wall_s={wall:.3f} per_replicate_s={wall / PILOT_REPLICATES:.4f}"
            + (f" R={design.relabellings}" if part.startswith("e_d") else "")
        )
    baseline = next(u for u in units if u.name == "aa")
    tracemalloc.start()
    evaluate_replicate(baseline, 0, dataclasses.replace(design, oc_seed=PILOT_SEED))
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    print(f"peak_traced_mb={peak / 1e6:.1f} (one replicate, users={design.base.users})")
    print(
        f"projected_s={project(design, units, seconds):.0f} "
        f"ceiling_s={design.wall_ceiling_seconds:g} B={design.replicates} "
        f"B_D={design.e_d_replicates} units={len(units)}"
    )
    return 0


def _unit_spec(unit: Unit, design: Design, fingerprint: str) -> dict:
    from abforensics import __version__

    return {
        "unit": unit.name,
        "cell": dataclasses.asdict(unit.config) | {"shape": unit.shape, "size": unit.size},
        "estimators": list(unit.estimators),
        "seed": design.oc_seed,
        "replicates": design.replicates,
        "e_d_replicates": design.e_d_replicates,
        "relabellings": design.relabellings,
        "library_versions": _versions(),
        "abforensics_version": __version__,
        "code_sha256": fingerprint,
    }


def _read_unit(path: Path):
    """(rows, run record), or None unless both the part and its sidecar read."""
    try:
        run = dict(json.loads(path.with_suffix(".json").read_text(encoding="utf-8"))["run"])
        return pd.read_parquet(path), run
    except (OSError, ValueError, KeyError):
        return None


def run_grid(
    folder, design: Design, *, jobs: int = 1, max_seconds=None, only=None, score_bands=True,
    label=None, config_sha256=None,
) -> int:  # fmt: skip
    """Compute, cache and tabulate the units; 3 is the time budget, 4 the wall ceiling."""
    from abforensics import __version__

    folder, label = Path(folder), label or Path(folder).as_posix()
    units = catalogue(design)
    if only not in (None, "all"):
        units = [u for u in units if u.name == only]
        if not units:
            print(f"case04: no unit is named {only}", file=sys.stderr)
            return 2
    fingerprint, started = code_fingerprint(), time.perf_counter()
    specs, paths, done = {}, {}, {}
    for unit in units:
        specs[unit.name] = spec = _unit_spec(unit, design, fingerprint)
        key = hashlib.sha256(json.dumps(spec, sort_keys=True).encode("utf-8")).hexdigest()
        paths[unit.name] = (folder / "parts" / f"{unit.name}_{key[:16]}.parquet", key)
        done[unit.name] = _read_unit(paths[unit.name][0])
    todo = [u for u in units if done[u.name] is None]

    executor = ProcessPoolExecutor(max_workers=jobs) if jobs > 1 else None
    try:
        seconds = timing(design, todo, jobs, executor)
        projected = project(design, todo, seconds)
        print(
            f"case04: projected {projected:.0f} s for {len(todo)} units still to compute, "
            f"ceiling {design.wall_ceiling_seconds:g} s",
            flush=True,
        )
        if projected > design.wall_ceiling_seconds:
            return 4
        (folder / "parts").mkdir(parents=True, exist_ok=True)
        truths = {u.name: dp.truth_of(u.shape, u.size) for u in units}
        _write_csv(
            folder / "oc_truths.csv",
            pd.DataFrame(
                [(u.name, k, truths[u.name][k]) for u in units for k in ESTIMANDS],
                columns=COLUMNS["oc_truths.csv"].split(),
            ),
        )
        cached = computed = 0
        for i, unit in enumerate(units, start=1):
            path, _ = paths[unit.name]
            if done[unit.name] is not None:
                print(f"case04: {unit.name} cached ({i}/{len(units)})", flush=True)
                cached += 1
                continue
            if max_seconds is not None and computed > 0:
                if time.perf_counter() - started > max_seconds:
                    print(f"case04: stopped after {max_seconds:g} s at unit {i}; rerun")
                    return 3
            t0 = time.perf_counter()
            tasks = [(unit, r, design) for r in range(design.replicates)]
            chunk = max(1, design.replicates // (jobs * 32))
            rows = [row for part in _map(executor, tasks, chunk) for row in part]
            run = {"seconds": round(time.perf_counter() - t0, 1), "jobs": jobs}
            run |= {"machine": platform.platform(), "python": platform.python_version()}
            tmp = path.with_name(f"{path.stem}.{os.getpid()}.tmp")
            pd.DataFrame(rows, columns=ROW_COLUMNS).to_parquet(tmp, index=False)
            os.replace(tmp, path)
            side = path.with_suffix(".json")
            tmp = side.with_name(f"{side.stem}.{os.getpid()}.json.tmp")
            text = json.dumps({**specs[unit.name], "run": run}, indent=2, sort_keys=True) + "\n"
            tmp.write_text(text, encoding="utf-8", newline="\n")
            os.replace(tmp, side)
            done[unit.name] = _read_unit(path)
            computed += 1
            print(
                f"case04: {unit.name} B={design.replicates:,} in {run['seconds']:.1f} s "
                f"({i}/{len(units)})",
                flush=True,
            )
    finally:
        if executor is not None:
            executor.shutdown()

    cells, counts, paired = [], [], []
    for unit in units:
        got = summarise_unit(unit, done[unit.name][0], truths[unit.name], design)
        for target, rows in zip((cells, counts, paired), got, strict=True):
            target.extend(rows)
    b_d = min(design.e_d_replicates, design.replicates)
    sharp = [u.name for u in catalogue(design) if _sharp_null(u)]
    scores = score_table(cells, design.replicates, b_d, sharp) if score_bands else []
    banded = {}
    for row in scores:
        if row["unit"] != "all" and row["id"] != "P2a_plan":
            banded[row["unit"], row["estimator"], row["estimand"], row["measure"]] = row
    for cell in cells:
        row = banded.get((cell["unit"], cell["estimator"], cell["estimand"], cell["measure"]))
        if row is not None:
            cell["band_id"] = row["id"]
            for key in ("band_low", "band_high", "band_class", "band_distance_se"):
                cell[key] = row[key]

    baseline = next((u for u in units if u.name == "aa"), None)
    contrasts, cov = _daily_tables(
        None if baseline is None else done["aa"][0],
        None if baseline is None else baseline.config,
    )
    frames = {
        "oc_cells.csv": cells,
        "oc_counts.csv": counts,
        "oc_paired.csv": paired,
        "oc_scores.csv": scores,
    }
    frames = {n: pd.DataFrame(v, columns=COLUMNS[n].split()) for n, v in frames.items()}
    frames |= {"oc_daily_contrasts.csv": contrasts, "oc_daily_cov.csv": cov}
    rows = {"oc_truths.csv": len(units) * len(ESTIMANDS)}
    for name, table in frames.items():
        _write_csv(folder / name, table)
        rows[name] = len(table)
        print(f"case04: wrote {label}/{name} rows={len(table)}", flush=True)
    runs = {u.name: done[u.name][1] for u in units}
    meta = {
        "case": "case04", "source": "simulated", "case_seed": design.seed_case,
        "oc_seed": design.oc_seed, "replicates": design.replicates, "e_d_replicates": b_d,
        "relabellings": design.relabellings, "unit_ids": [u.name for u in units],
        "sweep_points": sorted(design.sweep_users),
        "jackknife_min_users": _jackknife_min_users(cells, design),
        "code_sha256": fingerprint, "library_versions": _versions(),
        "abforensics_version": __version__, "config_sha256": config_sha256,
        "complete": only in (None, "all"), "only": only or "all", "tables": rows,
        "units": {n: {"file": paths[n][0].name, "key": paths[n][1]} for n in runs},
        "timing": {"seconds": seconds, "projected_seconds": projected,
                   "ceiling_seconds": design.wall_ceiling_seconds},
        "run": {"seconds": round(time.perf_counter() - started, 1), "jobs": jobs, "units": runs,
                "cached_units": cached, "computed_units": computed,
                "machine": platform.platform(), "python": platform.python_version()},
    }  # fmt: skip
    _write_json(folder / "oc_meta.json", meta)
    print(f"case04: wrote {label}/oc_meta.json", flush=True)
    return 0


def _read_config(root: Path) -> tuple:
    raw = (root / "case_studies" / CASE_FOLDER / "config.yaml").read_bytes()
    return load_design(yaml.safe_load(raw.decode("utf-8"))), hashlib.sha256(raw).hexdigest()


def cmd_oc(
    root, *, jobs=None, only=None, max_seconds=None, pilot_only=False, replicates=None, seed=None
) -> int:
    """`abf oc case04`: the record run, a trial run, or the timing pilot."""
    root = Path(root)
    trial = replicates is not None or seed is not None
    try:
        design, digest = _read_config(root)
        jobs = int(jobs if jobs is not None else default_jobs())
        if pilot_only:
            if trial or only is not None:
                print("abf oc case04: --pilot takes only --jobs", file=sys.stderr)
                return 2
            return pilot(design, jobs)
        label = "results/case04"
        if trial:
            if seed is None or seed == design.oc_seed:
                print(
                    "abf oc case04: a trial run needs --seed with a value other than the "
                    "record's seed",
                    file=sys.stderr,
                )
                return 2
            b = design.replicates if replicates is None else int(replicates)
            design = dataclasses.replace(
                design, oc_seed=seed, replicates=b, e_d_replicates=min(design.e_d_replicates, b)
            )
            label = "data/generated/case04_trial"
        return run_grid(
            root / label, design, jobs=jobs, max_seconds=max_seconds, only=only,
            score_bands=not trial, label=label, config_sha256=digest,
        )  # fmt: skip
    except (ValueError, OSError) as exc:
        print(f"abf oc case04: {exc}", file=sys.stderr)
        return 1


def cmd_run(root) -> int:
    """`abf run case04`: the baseline cell on the case seed, with no selection by outcome."""
    from abforensics import __version__

    root = Path(root)
    try:
        design, _ = _read_config(root)
        frame = dp.simulate_daily_panel(design.base, design.seed_case)
        rows = evaluate_frame(
            frame,
            dp.truth_of("null", 0.0),
            ("E-A", "E-B", "E-C", "E-D"),
            relabelling_sequence(design.seed_case),
            design.relabellings,
        )
        folder = root / "results" / "case04"
        folder.mkdir(parents=True, exist_ok=True)
        columns = [c for c in ROW_COLUMNS if c != "replicate" and c not in DAY_COLUMNS]
        _write_csv(folder / "run_cell.csv", pd.DataFrame(rows, columns=columns))
        _write_json(
            folder / "run_cell.json",
            {
                "case": "case04",
                "source": "simulated",
                "case_seed": design.seed_case,
                "relabellings": design.relabellings,
                "content_sha256": dp.content_sha256(frame),
                "abforensics_version": __version__,
                "library_versions": _versions(),
                "code_sha256": code_fingerprint(),
            },
        )
    except (ValueError, OSError) as exc:
        print(f"abf run case04: {exc}", file=sys.stderr)
        return 1
    print(f"case04: run source=simulated seed={design.seed_case} users={design.base.users}")
    print(f"case04: wrote results/case04/run_cell.csv rows={len(rows)}")
    return 0
