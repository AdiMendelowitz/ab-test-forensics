"""Run the Case 03 operating-characteristic grid on one hourly load series.

The module writes each estimator's truth before any replicate, evaluates every estimator of the
Case 03 design specification on common assignment draws, and reports every rate with its Monte
Carlo standard error and the share of draws it excludes. Each unit is cached on disk, so an
interrupted run resumes.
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
from collections import namedtuple
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import scipy
import yaml
from scipy import stats

from abforensics.inference import time_block as tb
from abforensics.inference.means import difference_in_means
from abforensics.simulation import surrogate_case03 as sc
from abforensics.simulation import switchback_load as sl
from abforensics.simulation.operating_characteristics import _mean, _rate, default_jobs

CASE_FOLDER = "03_when_time_becomes_the_unit"
OUTCOMES = ("adjusted", "unadjusted")
ONLY_CHOICES = ("all", "L1", "L2", "L4", "L6", "L12", "L24", "robustness")
STATUS_CODES = {"ok": 0, "fallback": 1, "no_variance": 2, "undefined": 3}
BRANCH_CODES = {"ship": 1, "hold": 2, "continue": 3}
FIELDS = ("estimate", "half_width", "covers", "reject", "status", "branch", "nq_first", "nq_second")
EXPOSURE = {"E-F": "hajek", "E-G": "switch_on", "E-H": "exit"}
JOINT_PARENTS = {
    "primary": (("E-G", "welch"), ("E-H", "one_dependent")),
    "alternative": (("E-G", "jackknife"), ("E-H", "welch")),
}
ESTIMAND = {"E-G": "tau_0", "E-H": "tau_1", "JOINT": "tau_0+tau_1"}
COLUMNS = (
    "series cell L k w delta rho outcome estimator method estimand extension rule_registered "
    "epochs B n_used excluded_share truth bias bias_mc_se coverage coverage_mc_se rejection "
    "rejection_mc_se rejection_kind mean_half_width ship ship_mc_se hold hold_mc_se continue "
    "continue_mc_se n_fallback n_no_variance n_undefined n_below_min mean_qualifying_first "
    "mean_qualifying_second flag_bias flag_coverage flag_rejection coverage_p_exact "
    "rejection_p_exact coverage_q_bh rejection_q_bh"
).split()
TRUTH_COLUMNS = "L k w delta rho estimator truth ref_tau_0 ref_tau_p ref_tau_1 gap".split()
CELL_COLUMNS = (
    "outcome estimator method w estimand truth estimate lower upper covers reject p_value "
    "status n_qualifying_first n_qualifying_second"
).split()
FETCH = (
    "abf {} case03 needs the fetched slices: run scripts/fetch_opsd.py with --year <year> and "
    "--manifest data/manifests/case03_<year>.json, or pass --synthetic"
)


@dataclass(frozen=True)
class Grid:
    lengths: tuple
    orders: tuple
    washouts: tuple
    deltas: tuple
    rhos: tuple
    committed: tuple

    def washouts_below(self, length: int) -> tuple:
        return tuple(w for w in self.washouts if w < length)


_AXES = ((1, 2, 4, 6, 12, 24), (1, 2, 4), (0, 1, 2, 4), (0.01, 0.02, 0.05), (0.0, 0.5, 1.0))
FROZEN_GRID = Grid(*_AXES, (4, 0.02, 0.5))


@dataclass(frozen=True)
class Settings:
    replicates: int = 2000
    exact_replicates: int = 200
    resamples: int = 999
    min_qualifying: int = 30
    flag_mc_se: float = 3.0
    robustness_years: tuple = (2017, 2018)


Key = namedtuple("Key", "cell k w delta rho outcome estimator method")
# role is "main" or "robustness"; series_seed is None for a fetched series
Series = namedtuple("Series", "name load baseline role series_seed source")
UnitContext = namedtuple(
    "UnitContext",
    "name series length load baseline settings seed keys layout truth parents joint_truth",
)


def load_design(config: dict) -> tuple[Grid, Settings]:
    """The frozen grid and settings of a config, or a ValueError naming the key that differs."""

    def need(ok: bool, name: str):
        if not ok:
            raise ValueError(f"config key {name} differs from the Case 03 design specification")

    seeds, design, cell = config["seeds"], config["design"], config["committed_cell"]
    need(seeds == {"case": sl.CASE_SEED, "oc": sl.OC_SEED, "surrogate": sc.SURROGATE_SEED}, "seeds")
    need(design["hours"] == 8760 and design["gamma"] == sl.GAMMA, "design")
    need(math.log(1 - design["floor_relative"]) == tb.SHIP_FLOOR, "design.floor_relative")
    committed = sl.SwitchbackConfig(**dict(cell, washouts=tuple(cell["washouts"])))
    need(committed == sl.SwitchbackConfig(), "committed_cell")
    g = config["grid"]
    parts = [tuple(g[name]) for name in ("L", "k", "w", "delta", "rho")]
    grid = Grid(*parts, (committed.k, committed.delta, committed.rho))
    need(grid == FROZEN_GRID, "grid")
    oc, default = config["operating_characteristics"], Settings()
    for name in ("exact_replicates", "resamples", "min_qualifying", "flag_mc_se"):
        need(oc[name] == getattr(default, name), f"operating_characteristics.{name}")
    need(tuple(oc["robustness_years"]) == default.robustness_years, "robustness_years")
    return grid, dataclasses.replace(default, replicates=int(oc["replicates"]))


def catalogue(grid: Grid, length: int, *, effect: bool, exact: bool) -> tuple[Key, ...]:
    """Every key of one unit in table order: the A/A block first, then the effect block."""
    keys: list[Key] = []
    washouts = grid.washouts_below(length)

    def add(cell, k, w, delta, rho, outcome, estimator, method):
        keys.append(Key(cell, k, w, delta, rho, outcome, estimator, method))

    def washout_keys(cell, k, delta, rho, outcome):
        for w in washouts:
            for estimator, method in (("E-B", "jackknife"), ("E-C", "one_dependent")):
                add(cell, k, w, delta, rho, outcome, estimator, method)
            for method in ("hac_L", "hac_2L"):
                add(cell, k, w, delta, rho, outcome, "E-D", method)

    def exposure_keys(cell, k, delta, rho, outcome, hour_exact):
        def put(estimator, method):
            add(cell, k, 0, delta, rho, outcome, estimator, method)

        put("E-E-hour", "bound")
        if hour_exact and exact:
            put("E-E-hour", "exact")
        put("E-F", "welch")
        if k <= length:
            put("E-F", "one_dependent")
        put("E-G", "welch")
        put("E-G", "jackknife")
        if k <= length:
            put("E-H", "one_dependent")
            put("E-H", "welch")
            put("JOINT", "primary")
            put("JOINT", "alternative")

    for outcome in OUTCOMES:
        add("aa", 0, 0, 0.0, 0.0, outcome, "E-A", "iid_welch")
        washout_keys("aa", 0, 0.0, 0.0, outcome)
        add("aa", 0, 0, 0.0, 0.0, outcome, "E-E-period", "bound")
        if exact:
            add("aa", 0, 0, 0.0, 0.0, outcome, "E-E-period", "exact")
        for k in grid.orders:
            exposure_keys("aa", k, 0.0, 0.0, outcome, True)
    cells = [(k, d, r) for k in grid.orders for d in grid.deltas for r in grid.rhos]
    for k, delta, rho in cells if effect else []:
        for outcome in OUTCOMES:
            committed = (k, delta, rho) == grid.committed
            add("effect", k, 0, delta, rho, outcome, "E-A", "iid_welch")
            washout_keys("effect", k, delta, rho, outcome)
            if k <= length:
                add("effect", k, 0, delta, rho, outcome, "E-E-period", "bound")
                if committed and exact:
                    add("effect", k, 0, delta, rho, outcome, "E-E-period", "exact")
            exposure_keys("effect", k, delta, rho, outcome, committed)
    return tuple(keys)


def replicate_assignment(hours: int, length: int, seed: int, rep: int) -> sl.Assignment:
    return sl.epoch_assign(hours, length, np.random.SeedSequence(seed, spawn_key=(length, rep)))


def exact_sequence(seed: int, length: int, rep: int) -> np.random.SeedSequence:
    return np.random.SeedSequence(seed, spawn_key=(length, rep, 1))


def joint_covers(result_g, result_h, truth_g, truth_h) -> bool:
    return tb.rectangle_covers(tb.bonferroni_rectangle(result_g, result_h), truth_g, truth_h)


def _outcome(x, baseline, outcome):
    y = np.log(x)
    return y - baseline if outcome == "adjusted" else y


def _iid_welch(y, a) -> tb.TimeBlockResult:
    y1, y0 = y[a == 1], y[a == 0]
    base = {"estimator": "E-A", "estimand": "tau_p", "variance_method": "IID Welch"}
    if min(len(y1), len(y0)) < 2:
        return tb.TimeBlockResult(**base, status="undefined", notes=("an arm has fewer than 2",))
    d = difference_in_means(y1, y0, estimand="tau_p", analysis_unit="hour", lift=False)
    estimate, se = d.absolute_difference, d.standard_error
    lower, upper = tb.normal_interval(estimate, se**2)
    p = float(2 * stats.norm.sf(abs(estimate) / se)) if se > 0 else None
    return tb.TimeBlockResult(
        **base, estimate=estimate, variance=se**2, standard_error=se, lower=lower, upper=upper,
        reject=bool(abs(estimate) > tb.Z95 * se), p_value=p,
    )  # fmt: skip


def _estimate_key(key, y, a, layout, length, results, sequence, resamples):
    """The TimeBlockResult of one key that is not JOINT, on the outcome y."""
    ids, pos, estimator = layout.epoch_id, layout.epoch_position, key.estimator
    if estimator == "E-A":
        return _iid_welch(y, a)
    if estimator == "E-B":
        return tb.epoch_difference(y, a, ids, pos, washout=key.w, variance="jackknife")
    if estimator == "E-C":
        return tb.epoch_difference(y, a, ids, pos, washout=key.w, variance="one_dependent")
    if estimator == "E-D":
        bandwidth = length if key.method == "hac_L" else 2 * length
        return tb.hac_difference(y, a, pos, bandwidth=bandwidth, washout=key.w)
    if estimator in EXPOSURE:
        contrast = EXPOSURE[estimator]
        return tb.exposure_contrast(y, a, ids, pos, k=key.k, contrast=contrast, variance=key.method)
    resolution = "period" if estimator == "E-E-period" else "hour"
    order = key.k or 1  # the A/A period key carries k = 0 and uses one period of carryover
    bound = results.get(key._replace(method="bound"))
    if bound is None:
        bound = tb.lag_p_effect(y, a, ids, k=order, resolution=resolution, L=length)
    if key.method == "bound":
        return bound
    p, _ = tb.ht_exact_test(
        y, ids, k=order, resolution=resolution, L=length, observed_abs=abs(bound.estimate),
        seed_sequence=sequence, R=resamples,
    )  # fmt: skip
    return tb.TimeBlockResult(
        estimator=bound.estimator, estimand="tau_p", variance_method="randomisation test",
        estimate=bound.estimate, reject=bool(p <= 0.05), p_value=p,
    )  # fmt: skip


def _evaluate(ctx, a, layout, sequence, run_exact, cells=("aa", "effect")):
    """Yield (index, key, result); a JOINT key yields its two parent results, or None."""
    results, group, y = {}, None, None
    for i, key in enumerate(ctx.keys):
        if key.cell not in cells or (key.method == "exact" and not run_exact):
            continue
        if key.estimator == "JOINT":
            pair = tuple(results.get(p) for p in ctx.parents[i])
            ok = all(r is not None and r.variance is not None for r in pair)
            yield i, key, pair if ok else None
            continue
        want = (key.cell, key.k if key.cell == "effect" else 0, key.delta, key.rho, key.outcome)
        if want != group:
            group, x = want, ctx.load
            if key.cell == "effect":
                x = sl.apply_intervention(ctx.load, a, delta=key.delta, rho=key.rho, k=key.k)
            y = _outcome(x, ctx.baseline, key.outcome)
        results[key] = res = _estimate_key(
            key, y, a, layout, ctx.length, results, sequence, ctx.settings.resamples
        )
        yield i, key, res


def evaluate_replicate(ctx: UnitContext, rep: int, *, exact: bool = True) -> dict:
    """Every key of the unit on draw rep, as one array of length n_keys per stored field."""
    n = len(ctx.keys)
    out = {
        "estimate": np.full(n, np.nan), "half_width": np.full(n, np.nan),
        "covers": np.full(n, -1, dtype=np.int8), "reject": np.full(n, -1, dtype=np.int8),
        "status": np.full(n, -1, dtype=np.int8), "branch": np.zeros(n, dtype=np.int8),
        "nq_first": np.full(n, -1, dtype=np.int32), "nq_second": np.full(n, -1, dtype=np.int32),
    }  # fmt: skip
    assignment = replicate_assignment(len(ctx.load), ctx.length, ctx.seed, rep)
    sequence = exact_sequence(ctx.seed, ctx.length, rep)
    run_exact = exact and rep < ctx.settings.exact_replicates
    for i, key, res in _evaluate(ctx, assignment.a, assignment.layout, sequence, run_exact):
        if key.estimator == "JOINT":
            out["status"][i] = STATUS_CODES["undefined" if res is None else "ok"]
            if res is not None:
                out["covers"][i] = joint_covers(*res, *ctx.joint_truth[i])
            continue
        truth = ctx.truth[i]
        out["status"][i] = STATUS_CODES[res.status]
        if res.estimate is not None:
            out["estimate"][i] = res.estimate
        if res.lower is not None:
            out["half_width"][i] = res.upper - res.estimate
            out["covers"][i] = res.lower <= truth <= res.upper
            if key.estimator == "E-B" and key.method == "jackknife":
                out["branch"][i] = BRANCH_CODES[tb.ship_rule(res.lower, res.upper)]
        if res.reject is not None:
            out["reject"][i] = res.reject
        if res.n_qualifying is not None:
            out["nq_first"][i], out["nq_second"][i] = res.n_qualifying
    return out


def _run_chunk(args):
    ctx, chunk, exact = args
    rows = [evaluate_replicate(ctx, rep, exact=exact) for rep in chunk]
    return {name: np.stack([row[name] for row in rows]) for name in FIELDS}


def run_unit(ctx: UnitContext, replicates: int, *, jobs: int, executor=None, exact: bool = True):
    """Arrays of shape (replicates, n_keys), identical for every worker count."""
    if executor is None or jobs == 1 or replicates < 2 * jobs:
        return _run_chunk((ctx, range(replicates), exact))
    chunks = [range(replicates)[i::jobs] for i in range(jobs)]
    futures = [executor.submit(_run_chunk, (ctx, chunk, exact)) for chunk in chunks]
    arrays = {}
    for chunk, future in zip(chunks, futures, strict=True):
        for name, part in future.result().items():
            shape = (replicates, len(ctx.keys))
            arrays.setdefault(name, np.empty(shape, dtype=part.dtype))[list(chunk)] = part
    return arrays


def make_context(series: Series, length: int, grid, settings, seed: int) -> UnitContext:
    main = series.role == "main"
    keys = catalogue(grid, length, effect=main, exact=main)
    layout = sl.epoch_layout(len(series.load), length)
    truths, truth, parents, joint_truth = {}, np.full(len(keys), np.nan), {}, {}

    def of(key):
        ids = key[1:5]  # (k, w, delta, rho)
        if ids not in truths:
            k, w, delta, rho = ids
            truths[ids] = sl.estimator_truths(series.load, layout, k=k, w=w, delta=delta, rho=rho)
        return truths[ids]

    for i, key in enumerate(keys):
        if key.estimator == "JOINT":
            pair = [key._replace(estimator=e, method=m) for e, m in JOINT_PARENTS[key.method]]
            parents[i] = tuple(pair)
            both = (of(pair[0])["E-G"], of(pair[1])["E-H"]) if key.cell == "effect" else (0.0, 0.0)
            joint_truth[i] = both
        else:
            truth[i] = 0.0 if key.cell == "aa" else of(key)[key.estimator]
    name = f"{series.name}_L{length}"
    return UnitContext(
        name, series.name, length, series.load, series.baseline, settings, seed, keys, layout,
        truth, parents, joint_truth,
    )  # fmt: skip


def truth_table(load, grid: Grid, lengths) -> pd.DataFrame:
    """One row per estimator truth, written before any replicate; gap is never scored as bias."""
    load, rows = np.asarray(load, dtype=float), []
    reference = {"E-G": "ref_tau_0", "E-H": "ref_tau_1"}
    for length in lengths:
        layout = sl.epoch_layout(len(load), length)
        cells = [(k, d, r) for k in grid.orders for d in grid.deltas for r in grid.rhos]
        for (k, delta, rho), w in ((c, w) for c in cells for w in grid.washouts_below(length)):
            t = sl.estimator_truths(load, layout, k=k, w=w, delta=delta, rho=rho)
            others = ("E-A", "E-E-hour", "E-E-period", "E-F", "E-G", "E-H") if w == 0 else ()
            for estimator in ("E-B", "E-C", "E-D") + others:
                if t[estimator] is not None:
                    gap = t[estimator] - t[reference.get(estimator, "ref_tau_p")]
                    refs = (t["ref_tau_0"], t["ref_tau_p"], t["ref_tau_1"])
                    rows.append((length, k, w, delta, rho, estimator, t[estimator], *refs, gap))
    return pd.DataFrame(rows, columns=TRUTH_COLUMNS)


def _add(row: dict, name: str, values, *, rate: bool = True) -> None:
    stat = (_rate if rate else _mean)(pd.Series(values))
    row[name], row[name + "_mc_se"] = stat[""], stat["_mc_se"]


def summarise(ctx: UnitContext, arrays: dict) -> pd.DataFrame:
    """One row per key: rates over used draws, each with its Monte Carlo SE and excluded share."""
    st, keys = ctx.settings, ctx.keys
    reps, n = arrays["status"].shape
    index = {key: i for i, key in enumerate(keys)}
    sched = np.ones((reps, n), dtype=bool)
    exact_cols = [i for i, key in enumerate(keys) if key.method == "exact"]
    sched[:, exact_cols] = (np.arange(reps) < st.exact_replicates)[:, None]
    status, q1, q2 = arrays["status"], arrays["nq_first"], arrays["nq_second"]
    status_ok = (status == 0) | (status == 1)
    q_ok = (q1 < 0) | ((q1 >= st.min_qualifying) & (q2 >= st.min_qualifying))
    for i, pair in ctx.parents.items():
        g, h = (index[p] for p in pair)
        status_ok[:, i] = status_ok[:, g] & status_ok[:, h]
        q_ok[:, i] = q_ok[:, g] & q_ok[:, h]
    used, below = sched & status_ok & q_ok, sched & status_ok & ~q_ok
    rows = []
    for j, key in enumerate(keys):
        u, truth, joint = used[:, j], float(ctx.truth[j]), key.estimator == "JOINT"
        b, n_used = int(sched[:, j].sum()), int(used[:, j].sum())
        rule = key.estimator == "E-B" and key.method == "jackknife"
        row = {
            "series": ctx.series, "cell": key.cell, "L": ctx.length, "k": key.k, "w": key.w,
            "delta": key.delta, "rho": key.rho, "outcome": key.outcome,
            "estimator": key.estimator, "method": key.method,
            "estimand": ESTIMAND.get(key.estimator, "tau_p"), "extension": key.k > ctx.length,
            "rule_registered": bool(
                rule and key.cell == "effect" and key.w == key.k and key.k < ctx.length
            ),
            "epochs": ctx.layout.n_epochs, "B": b, "n_used": n_used,
            "excluded_share": 1 - n_used / b if b else math.nan, "truth": truth,
        }  # fmt: skip
        est = arrays["estimate"][:, j]
        _add(row, "bias", est[u & np.isfinite(est)] - truth, rate=False)
        counts = {}
        for name, field in (("coverage", "covers"), ("rejection", "reject")):
            flag = arrays[field][:, j]
            _add(row, name, flag[u & (flag != -1)] == 1)
            counts[name] = (int((flag[u & (flag != -1)] == 1).sum()), int((u & (flag != -1)).sum()))
        row["rejection_kind"] = "" if joint else ("type_i" if truth == 0.0 else "power")
        half = arrays["half_width"][:, j]
        shown = u & np.isfinite(half)
        row["mean_half_width"] = float(half[shown].mean()) if shown.any() else math.nan
        branch = arrays["branch"][:, j]
        for name, code in (("ship", 1), ("hold", 2), ("continue", 3)):
            _add(row, name, branch[u & (branch != 0)] == code if rule else np.zeros(0, bool))
        for name, code in (("n_fallback", 1), ("n_no_variance", 2), ("n_undefined", 3)):
            row[name] = int((sched[:, j] & (status[:, j] == code)).sum())
        row["n_below_min"] = int(below[:, j].sum())
        for name, q in (("mean_qualifying_first", q1), ("mean_qualifying_second", q2)):
            have = u & (q[:, j] >= 0)
            row[name] = float(q[have, j].mean()) if have.any() and not joint else math.nan
        kind = row["rejection_kind"] == "type_i"
        for name, nominal, on in (
            ("bias", 0.0, 1),
            ("coverage", 0.95, 1),
            ("rejection", 0.05, kind),
        ):
            value, se = row[name], row[name + "_mc_se"]
            off = not on or math.isnan(value)
            if name != "bias":
                hits, size = counts[name]
                if not off:
                    se = math.sqrt(nominal * (1 - nominal) / size)
                p = math.nan if off else stats.binomtest(hits, size, nominal).pvalue
                row[name + "_p_exact"] = float(p)
            row["flag_" + name] = None if off else bool(abs(value - nominal) > st.flag_mc_se * se)
        rows.append(row)
    return pd.DataFrame(rows, columns=COLUMNS)


def _clean(value):
    """Plain JSON types, every float rounded to 10 significant digits."""
    if isinstance(value, dict):
        return {str(k): _clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v) for v in value]
    value = value.item() if isinstance(value, np.generic) else value
    return float(f"{value:.10g}") if isinstance(value, float) else value


def _write_csv(path: Path, frame: pd.DataFrame) -> None:
    frame.to_csv(path, index=False, lineterminator="\n", float_format="%.10g")


def _write_json(path: Path, obj) -> None:
    text = json.dumps(_clean(obj), indent=2, sort_keys=True, allow_nan=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def code_fingerprint() -> str:
    """SHA-256 of the LF-normalised sources whose behaviour determines a replicate's rows."""
    from abforensics.inference import means, resampling

    h = hashlib.sha256()
    for module in (sys.modules[__name__], sl, tb, means, resampling, sc):
        h.update(inspect.getsource(module).replace("\r\n", "\n").encode("utf-8"))
    return h.hexdigest()


def _versions() -> dict:
    return {"numpy": np.__version__, "pandas": pd.__version__, "scipy": scipy.__version__}


def _source_sha256(root: Path):
    try:
        return json.loads((root / "data/manifests/case03.json").read_text("utf-8"))["source_sha256"]
    except (OSError, ValueError, KeyError):
        return None


def _check_source(root: Path, info: dict, rel: Path) -> None:
    if info.get("source_sha256") != _source_sha256(root):
        raise sl.SliceUnavailable(f"{rel.as_posix()} source_sha256 differs from case03.json")


def load_year(root, year: int):
    """(utc, load, slice_sha256) of one fetched year, after every check of its manifest."""
    root, rows = Path(root), 8784 if year == 2016 else 8760
    slice_rel = Path(f"data/raw/opsd/opsd_de_load_{year}.csv")
    manifest_rel = Path(f"data/manifests/case03_{year}.json")
    if year == 2018:
        manifest_rel = Path("data/manifests/case03.json")
    for rel in (slice_rel, manifest_rel):
        if not (root / rel).is_file():
            raise sl.SliceUnavailable(f"{rel.as_posix()} is missing")
    info = json.loads((root / manifest_rel).read_text(encoding="utf-8"))
    if info.get("year") != year or info.get("row_count") != rows:
        raise sl.SliceUnavailable(f"{manifest_rel.as_posix()} does not hold {year} and {rows} rows")
    digest = hashlib.sha256((root / slice_rel).read_bytes()).hexdigest()
    if info.get("slice_sha256") != digest:
        raise sl.SliceUnavailable(f"{manifest_rel.as_posix()} slice_sha256 differs from the slice")
    _check_source(root, info, manifest_rel)
    raw = pd.read_csv(root / slice_rel, usecols=["utc_timestamp", sc.LOAD_COLUMN])
    utc = pd.DatetimeIndex(pd.to_datetime(raw["utc_timestamp"], utc=True))
    load = raw[sc.LOAD_COLUMN].to_numpy(dtype=float)
    if len(raw) != rows or not np.isfinite(load).all() or (load <= 0).any():
        raise sl.SliceUnavailable(f"{slice_rel.as_posix()} is not {rows} positive finite loads")
    if (utc[1:] - utc[:-1] != pd.Timedelta(hours=1)).any():
        raise sl.SliceUnavailable(f"{slice_rel.as_posix()} is not consecutive hourly stamps")
    return utc, load, digest


def build_series(root, *, synthetic: bool, only: str | None, settings: Settings):
    """(series list, meta fields) for the requested group; the main series comes first."""
    root, series, slices = Path(root), [], {}
    if synthetic or only != "robustness":
        utc, load, h, source = sl.load_series(root, synthetic=synthetic)
        if not synthetic:
            info = json.loads((root / sl.MANIFEST_2019_RELPATH).read_text(encoding="utf-8"))
            _check_source(root, info, sl.MANIFEST_2019_RELPATH)
            slices[2019] = info["slice_sha256"]
        name, seed = ("simulated", sc.SURROGATE_SEED) if synthetic else ("opsd_2019", None)
        series.append(Series(name, load, sl.baseline_hour_of_week(utc, h), "main", seed, source))
    if not synthetic and only in (None, "all", "robustness"):
        years = {y: load_year(root, y) for y in (2016, 2017, 2018)}
        for year in settings.robustness_years:
            (prior_utc, prior_load, prior_sha), (utc, load, digest) = years[year - 1], years[year]
            baseline = sl.baseline_hour_of_week(utc, sl.fit_baseline(prior_utc, prior_load))
            slices[year - 1], slices[year] = prior_sha, digest
            series.append(Series(f"opsd_{year}", load, baseline, "robustness", None, "opsd"))
        utc, load, h, source = sl.load_series(root, synthetic=True)
        baseline = sl.baseline_hour_of_week(utc, h)
        series.append(Series("simulated", load, baseline, "robustness", sc.SURROGATE_SEED, source))
    shas = {str(y): slices[y] for y in sorted(slices)}
    return series, {"source_sha256": _source_sha256(root), "slices": shas}


def _read_sidecar(path: Path):
    try:
        return dict(json.loads(path.read_text(encoding="utf-8")).get("run", {}))
    except (OSError, ValueError):
        return None


def _to_long(arrays: dict) -> pd.DataFrame:
    reps, n = arrays["estimate"].shape
    frame = pd.DataFrame(
        {"replicate": np.repeat(np.arange(reps, dtype=np.int32), n),
         "key": np.tile(np.arange(n, dtype=np.int32), reps)}
    )  # fmt: skip
    return frame.assign(**{name: arrays[name].reshape(-1) for name in FIELDS})


def _from_long(frame: pd.DataFrame, reps: int, n: int) -> dict:
    if len(frame) != reps * n:
        raise ValueError("a cached unit has the wrong number of rows")
    return {name: frame[name].to_numpy().reshape(reps, n) for name in FIELDS}


def _select(units, only):
    if only in (None, "all"):
        return list(units)
    if only == "robustness":
        return [(s, length) for s, length in units if s.role == "robustness"]
    return [(s, length) for s, length in units if s.role == "main" and only == f"L{length}"]


def _unit_spec(ctx, s, grid, settings, seed, fingerprint) -> dict:
    from abforensics import __version__

    digest = {
        f"{name}_sha256": hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()
        for name, a in (("load", s.load), ("baseline", s.baseline))
    }
    return {
        "unit": ctx.name, "role": s.role, "grid": dataclasses.asdict(grid), "seed": seed,
        "replicates": settings.replicates, "exact_replicates": settings.exact_replicates,
        "resamples": settings.resamples, "min_qualifying": settings.min_qualifying,
        "series_seed": s.series_seed, "abforensics_version": __version__,
        "library_versions": _versions(), "code_sha256": fingerprint, **digest,
    }  # fmt: skip


def add_bh(table: pd.DataFrame) -> pd.DataFrame:
    """Benjamini-Hochberg q-values over every exact p-value of one table, as information."""
    table, names = table.copy(), ("coverage", "rejection")
    p = np.concatenate([table[n + "_p_exact"].to_numpy(dtype=float) for n in names])
    q = np.full(p.shape, np.nan)
    have = np.isfinite(p)
    if have.any():
        q[have] = stats.false_discovery_control(p[have], method="bh")
    for i, n in enumerate(names):
        table[n + "_q_bh"] = q[i * len(table) : (i + 1) * len(table)]
    return table


def run_grid(
    folder, series, grid, settings, *, seed=sl.OC_SEED, jobs=1, max_seconds=None, only=None,
    label=None, meta_extra=None,
) -> int:  # fmt: skip
    """Compute, cache and tabulate the requested units; 3 means stopped by the budget."""
    from abforensics import __version__

    folder, label, meta_extra = Path(folder), label or Path(folder).as_posix(), meta_extra or {}
    for s in series:
        if (s.source == "opsd") != (s.series_seed is None):
            raise ValueError(f"series {s.name}: a fetched series has no seed, a simulated one has")
    roles = ("main", "robustness")
    units = [(s, n) for role in roles for s in series if s.role == role for n in grid.lengths]
    chosen = _select(units, only)
    if not chosen:
        print(f"case03: no unit matches --only {only}", file=sys.stderr)
        return 2
    if only not in (None, "all"):
        # only a missing record lets a partial run through; one that cannot be read may be complete
        try:
            meta = json.loads((folder / "oc_meta.json").read_text(encoding="utf-8"))
            held = "a complete record" if meta.get("complete") is True else None
        except FileNotFoundError:
            held = None
        except (OSError, ValueError, AttributeError):
            held = "a record that could not be read"
        if held:
            print(
                f"case03: {folder} holds {held}; a partial run (--only {only}) would "
                "overwrite it. Use another folder or remove the record.",
                file=sys.stderr,
            )
            return 2
    (folder / "parts").mkdir(parents=True, exist_ok=True)
    lengths = sorted({n for s, n in chosen if s.role == "main"})
    main = [s for s in series if s.role == "main"]
    empty = pd.DataFrame(columns=TRUTH_COLUMNS)
    truths = truth_table(main[0].load, grid, lengths) if lengths else empty
    _write_csv(folder / "oc_truths.csv", truths)
    print(f"case03: wrote {label}/oc_truths.csv rows={len(truths)}", flush=True)
    fingerprint, started, computed = code_fingerprint(), time.perf_counter(), 0
    frames: dict[str, list] = {"oc_aa.csv": [], "oc_effect.csv": [], "oc_robustness.csv": []}
    manifest, runs = {}, {}
    executor = ProcessPoolExecutor(max_workers=jobs) if jobs > 1 else None
    try:
        for i, (s, length) in enumerate(chosen, start=1):
            ctx = make_context(s, length, grid, settings, seed)
            spec = _unit_spec(ctx, s, grid, settings, seed, fingerprint)
            key = hashlib.sha256(json.dumps(spec, sort_keys=True).encode("utf-8")).hexdigest()
            path = folder / "parts" / f"{ctx.name}_{key[:16]}.parquet"
            sidecar = path.with_suffix(".json")
            run = _read_sidecar(sidecar) if path.exists() else None
            if run is not None:
                arrays = _from_long(pd.read_parquet(path), settings.replicates, len(ctx.keys))
                print(f"case03: {ctx.name} cached ({i}/{len(chosen)})", flush=True)
            else:
                if max_seconds is not None and computed > 0:
                    if time.perf_counter() - started > max_seconds:
                        stop = f"stopped after {max_seconds:g} s at unit {i}/{len(chosen)}; rerun"
                        print(f"case03: {stop}")
                        return 3
                t0 = time.perf_counter()
                arrays = run_unit(ctx, settings.replicates, jobs=jobs, executor=executor)
                run = {"seconds": round(time.perf_counter() - t0, 1), "jobs": jobs}
                run |= {"machine": platform.platform(), "python": platform.python_version()}
                tmp = path.with_name(f"{path.stem}.{os.getpid()}.tmp")
                _to_long(arrays).to_parquet(tmp, index=False)
                os.replace(tmp, path)
                tmp_side = sidecar.with_name(f"{sidecar.stem}.{os.getpid()}.json.tmp")
                text = json.dumps({**spec, "run": run}, indent=2, sort_keys=True) + "\n"
                tmp_side.write_text(text, encoding="utf-8", newline="\n")
                os.replace(tmp_side, sidecar)
                computed += 1
                print(
                    f"case03: {ctx.name} B={settings.replicates:,} epochs={ctx.layout.n_epochs} "
                    f"in {run['seconds']:.1f} s ({i}/{len(chosen)})",
                    flush=True,
                )
            manifest[ctx.name] = {"file": path.name, "key": key, "replicates": settings.replicates}
            runs[ctx.name] = run
            table = summarise(ctx, arrays)
            if s.role == "robustness":
                frames["oc_robustness.csv"].append(table)
            else:
                frames["oc_aa.csv"].append(table[table["cell"] == "aa"])
                frames["oc_effect.csv"].append(table[table["cell"] == "effect"])
    finally:
        if executor is not None:
            executor.shutdown()
    rows, flags = {"oc_truths.csv": len(truths)}, {}
    for name, pieces in frames.items():
        table = pd.concat(pieces, ignore_index=True) if pieces else pd.DataFrame(columns=COLUMNS)
        table = add_bh(table)
        names = ("coverage", "rejection")
        tests = sum(
            int(np.isfinite(table[n + "_p_exact"].to_numpy(dtype=float)).sum()) for n in names
        )
        flagged = sum(
            int(table["flag_" + n].map(lambda v: v is not None and v == 1).sum()) for n in names
        )
        expected = tests * 2 * stats.norm.sf(settings.flag_mc_se)
        flags[name] = {
            "tests": tests,
            "flagged": flagged,
            "expected_false_flags_if_nominal": expected,
        }
        _write_csv(folder / name, table)
        rows[name] = len(table)
        print(f"case03: wrote {label}/{name} rows={len(table)}", flush=True)
    meta = {
        "case": "case03", "source": sorted({s.source for s in series}),
        "series": [s.name for s in series], "series_seed": {s.name: s.series_seed for s in series},
        "oc_seed": seed, "replicates": settings.replicates, "only": only or "all",
        "complete": only in (None, "all"), "grid": dataclasses.asdict(grid),
        "settings": dataclasses.asdict(settings), "units": manifest, "tables": rows, "flags": flags,
        "epochs": {str(n): sl.epoch_layout(len(series[0].load), n).n_epochs for n in grid.lengths},
        "code_sha256": fingerprint, "library_versions": _versions(), **meta_extra,
        "abforensics_version": __version__,
        "run": {
            "seconds": round(time.perf_counter() - started, 1), "jobs": jobs, "units": runs,
            "machine": platform.platform(), "python": platform.python_version(),
        },
    }  # fmt: skip
    _write_json(folder / "oc_meta.json", meta)
    print(f"case03: wrote {label}/oc_meta.json", flush=True)
    return 0


def cmd_oc(
    root, *, replicates=None, seed=None, jobs=None, max_seconds=None, synthetic=False, only=None
) -> int:
    """`abf oc case03`: the grid on the fetched series (the record run) or on the surrogate."""
    root = Path(root)
    if seed is not None and seed != sl.OC_SEED and not synthetic:
        print(f"abf oc case03: the OC seed is fixed at {sl.OC_SEED}", file=sys.stderr)
        return 2
    if only is not None and only not in ONLY_CHOICES:
        print(f"abf oc case03: --only must be one of {', '.join(ONLY_CHOICES)}", file=sys.stderr)
        return 2
    path = root / "case_studies" / CASE_FOLDER / "config.yaml"
    try:
        grid, settings = load_design(yaml.safe_load(path.read_text(encoding="utf-8")))
        if replicates is not None:
            settings = dataclasses.replace(settings, replicates=int(replicates))
        if settings.replicates < 2 or (jobs is not None and jobs < 1):
            print(
                "abf oc case03: replicates must be at least 2 and jobs at least 1", file=sys.stderr
            )
            return 2
        if synthetic and only == "robustness":
            print("abf oc case03: --synthetic has no robustness units", file=sys.stderr)
            return 2
        try:
            series, extra = build_series(root, synthetic=synthetic, only=only, settings=settings)
        except sl.SliceUnavailable as exc:
            print(FETCH.format("oc"), f"\nfailed check: {exc}", file=sys.stderr)
            return 2
        label = "data/generated/case03_synthetic/oc" if synthetic else "results/case03"
        return run_grid(
            root / label, series, grid, settings, seed=sl.OC_SEED if seed is None else int(seed),
            jobs=int(jobs if jobs is not None else default_jobs()), max_seconds=max_seconds,
            only=only, label=label, meta_extra=extra,
        )  # fmt: skip
    except (ValueError, OSError) as exc:
        print(f"abf oc case03: {exc}", file=sys.stderr)
        return 1


def run_cell(utc, load, h, source, *, resamples: int = 999):
    """The committed cell on the case seed draw: every effect key at w in (0, 4), both outcomes."""
    cfg = sl.SwitchbackConfig()
    cell = (cfg.k, cfg.delta, cfg.rho)
    grid = Grid((cfg.L,), (cfg.k,), cfg.washouts, (cfg.delta,), (cfg.rho,), cell)
    baseline = sl.baseline_hour_of_week(utc, h)
    series = Series("committed", np.asarray(load, float), baseline, "main", 0, source)
    ctx = make_context(series, cfg.L, grid, Settings(resamples=resamples), sl.CASE_SEED)
    assignment = sl.epoch_assign(len(load), cfg.L, np.random.SeedSequence(sl.CASE_SEED))
    sequence = np.random.SeedSequence(sl.CASE_SEED, spawn_key=(1,))
    rows = []
    for i, key, res in _evaluate(ctx, assignment.a, assignment.layout, sequence, True, ("effect",)):
        row = {"outcome": key.outcome, "estimator": key.estimator, "method": key.method}
        row |= {"w": key.w, "estimand": ESTIMAND.get(key.estimator, "tau_p")}
        if key.estimator == "JOINT":
            row["status"] = "undefined" if res is None else "ok"
            row["covers"] = None if res is None else joint_covers(*res, *ctx.joint_truth[i])
        else:
            truth = row["truth"] = ctx.truth[i]
            row |= {"estimate": res.estimate, "lower": res.lower, "upper": res.upper}
            row |= {"reject": res.reject, "p_value": res.p_value, "status": res.status}
            row["covers"] = None if res.lower is None else res.lower <= truth <= res.upper
            row["n_qualifying_first"], row["n_qualifying_second"] = res.n_qualifying or (None, None)
        rows.append(row)
    info = {"config": dataclasses.asdict(cfg), "case_seed": sl.CASE_SEED, "source": source}
    info |= {"n_epochs": assignment.layout.n_epochs, "resamples": resamples}
    info["treated_epochs"] = int(assignment.coins.sum())
    return pd.DataFrame(rows, columns=CELL_COLUMNS), info


def cmd_run(root, *, synthetic: bool = False) -> int:
    """`abf run case03`: the committed cell, on the fetched 2019 slice or the surrogate."""
    from abforensics import __version__

    root = Path(root)
    try:
        series = None
        if not synthetic:
            try:
                series = sl.load_series(root, synthetic=False)
                info = json.loads((root / sl.MANIFEST_2019_RELPATH).read_text(encoding="utf-8"))
                _check_source(root, info, sl.MANIFEST_2019_RELPATH)
            except sl.SliceUnavailable as exc:
                print(FETCH.format("run"), f"\nfailed check: {exc}", file=sys.stderr)
                series = None
        utc, load, h, source = series or sl.load_series(root, synthetic=True)
        table, info = run_cell(utc, load, h, source)
    except (ValueError, OSError) as exc:
        print(f"abf run case03: {exc}", file=sys.stderr)
        return 1
    real = source == "opsd"
    folder = "results/case03" if real else "data/generated/case03_synthetic"
    (root / folder).mkdir(parents=True, exist_ok=True)
    _write_csv(root / folder / "run_cell.csv", table)
    meta = {"case": "case03", "source": source, "series": "opsd_2019" if real else "simulated"}
    meta |= {"series_seed": None if real else sc.SURROGATE_SEED, "oc_seed": sl.OC_SEED, **info}
    meta |= {"abforensics_version": __version__, "library_versions": _versions()}
    _write_json(root / folder / "run_cell.json", meta | {"code_sha256": code_fingerprint()})
    cfg = sl.SwitchbackConfig()
    print(
        f"case03: run source={source} L={cfg.L} k={cfg.k} delta={cfg.delta:g} rho={cfg.rho:g} "
        f"seed={sl.CASE_SEED} epochs={info['n_epochs']} treated_epochs={info['treated_epochs']}"
    )
    print(f"case03: wrote {folder}/run_cell.csv rows={len(table)}")
    return 0
