"""The Case 03 switchback design on an hourly load series, with a simulated incentive.

The module builds the Case 03 switchback design on an hourly load series, applies a simulated and
disclosed demand-shifting incentive with a deterministic rebound, and writes the per-estimator
truths before any replicate runs.

Reference: Bojinov, Simchi-Levi and Zhao (2023), Design and Analysis of Switchback Experiments,
Management Science 69(7), 3759 to 3777.
"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from abforensics.simulation.surrogate_case03 import (
    LOAD_COLUMN,
    PARAMS_RELPATH,
    SURROGATE_SEED,
    hour_of_week,
    load_params,
    simulate_load,
)

# Hours are 1 to T in the docstrings and 0-based in arrays.
CASE_SEED = 2794105013
OC_SEED = 2959726433
GAMMA = 0.5
ESTIMATOR_IDS = ("E-A", "E-B", "E-C", "E-D", "E-E-hour", "E-E-period", "E-F", "E-G", "E-H")
SLICE_2019_RELPATH = Path("data/raw/opsd/opsd_de_load_2019.csv")
MANIFEST_2019_RELPATH = Path("data/manifests/case03_2019.json")
STAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


class SliceUnavailable(ValueError):  # noqa: N818
    """The fetched 2019 slice or its manifest is missing or mismatched."""


@dataclass(frozen=True)
class SwitchbackConfig:
    """The committed cell of the Case 03 design specification (section 5)."""

    L: int = 6
    k: int = 4
    delta: float = 0.02
    rho: float = 0.5
    gamma: float = GAMMA
    washouts: tuple[int, ...] = (0, 4)

    def __post_init__(self):
        ok = self.L >= 1 and self.k >= 1 and 0 <= self.delta < 1 and 0 <= self.rho <= 1
        ok = ok and 0 < self.gamma <= 1 and all(0 <= w < self.L for w in self.washouts)
        if not ok:
            raise ValueError(f"invalid switchback configuration: {self}")


@dataclass(frozen=True, eq=False)
class EpochLayout:
    T: int
    L: int
    points: np.ndarray
    epoch_id: np.ndarray
    epoch_position: np.ndarray
    n_epochs: int


@dataclass(frozen=True, eq=False)
class Assignment:
    layout: EpochLayout
    coins: np.ndarray
    a: np.ndarray


def epoch_layout(T: int, L: int) -> EpochLayout:  # noqa: N803
    """Randomisation points at hours 1, 2L + 1, 3L + 1, ..., (n_e - 2)L + 1 with n_e = T / L."""
    if L < 1 or T % L or T // L < 4:
        raise ValueError(f"T={T} must be a multiple of L={L} with T / L at least 4")
    points = np.array([1, *range(2 * L + 1, (T // L - 2) * L + 2, L)])
    hours = np.arange(1, T + 1)
    epoch_id = np.searchsorted(points, hours, side="right") - 1
    return EpochLayout(T, L, points, epoch_id, hours - points[epoch_id] + 1, len(points))


def epoch_assign(T: int, L: int, seed, *, p: float = 0.5) -> Assignment:  # noqa: N803
    """One coin per epoch, `default_rng(SeedSequence).random(n_epochs) < p`, fixed for the epoch."""
    if not 0 < p < 1:
        raise ValueError(f"p must lie strictly between 0 and 1, got {p}")
    layout = epoch_layout(T, L)
    ss = seed if isinstance(seed, np.random.SeedSequence) else np.random.SeedSequence(seed)
    coins = np.random.default_rng(ss).random(layout.n_epochs) < p
    return Assignment(layout, coins, coins[layout.epoch_id].astype(int))


def repayment_weights(k: int, gamma: float = GAMMA) -> np.ndarray:
    """g_j proportional to gamma ** j for j = 1..k, summing to 1."""
    g = gamma ** np.arange(1, k + 1)
    return g / g.sum()


def apply_intervention(load, a, *, delta, rho, k, gamma=GAMMA) -> np.ndarray:
    """x_t = l_t (1 - delta a_t) + rho delta sum_{j=1..k} g_j l_{t-j} a_{t-j}, from hour 1."""
    load = np.asarray(load, dtype=float)
    a = np.asarray(a, dtype=float)
    if load.ndim != 1 or load.shape != a.shape:
        raise ValueError("load and a must be one-dimensional arrays of the same length")
    x = load * (1 - delta * a)
    treated = load * a
    for j, g in enumerate(repayment_weights(k, gamma), start=1):
        if j < len(load):
            x[j:] += rho * delta * g * treated[:-j]
    return x


def tau_p_contrast(load, *, delta, rho, k, gamma=GAMMA) -> np.ndarray:
    """Y_t(1, ..., 1) - Y_t(0, ..., 0) over hours t - k to t; NaN for hours 1 to k."""
    load = np.asarray(load, dtype=float)
    n = len(load)
    out = np.full(n, np.nan)
    if n > k:
        g = repayment_weights(k, gamma)
        paid = sum(gj * load[k - j : n - j] for j, gj in enumerate(g, start=1))
        out[k:] = np.log((load[k:] * (1 - delta) + rho * delta * paid) / load[k:])
    return out


def tau_1_contrast(load, *, delta, rho, k, gamma=GAMMA) -> np.ndarray:
    """Entry [s, j - 1]: hour s as the j-th control hour after k treated hours; NaN for s <= k."""
    load = np.asarray(load, dtype=float)
    n = len(load)
    out = np.full((n, k), np.nan)
    if n > k:
        g = repayment_weights(k, gamma)
        share = np.array([gi * load[k - i : n - i] / load[k:] for i, gi in enumerate(g, start=1)])
        out[k:] = np.log1p(rho * delta * np.cumsum(share[::-1], axis=0)[::-1].T)
    return out


def _window_epochs(layout: EpochLayout, k: int) -> np.ndarray:
    """Distinct epochs among hours t - k to t, 0 for t <= k (epoch ids never decrease)."""
    out = np.zeros(layout.T, dtype=int)
    out[k:] = layout.epoch_id[k:] - layout.epoch_id[: layout.T - k] + 1
    return out


def estimator_truths(load, layout, *, k, w, delta, rho, gamma=GAMMA) -> dict:
    """Per-estimator truths (weights of section 4 of the design specification) and references."""
    load = np.asarray(load, dtype=float)
    n, length = layout.T, layout.L
    if len(load) != n:
        raise ValueError(f"load has {len(load)} hours, the layout has {n}")
    if not 0 <= w < length:
        raise ValueError(f"washout {w} must satisfy 0 <= w < L = {length}")
    if n <= 2 * k:
        raise ValueError("the series must be longer than 2k hours")
    kw = {"delta": delta, "rho": rho, "k": k, "gamma": gamma}
    tp, t1 = tau_p_contrast(load, **kw), tau_1_contrast(load, **kw)
    tau_0 = float(np.log1p(-delta))
    hours = np.arange(1, n + 1)
    valid = hours > k
    retained = valid & (layout.epoch_position > w)
    weight = 0.5 ** _window_epochs(layout, k)
    inside = (layout.epoch_id >= 1) & (layout.epoch_position <= k)
    eligible = k <= length
    ref_1 = float(np.mean([t1[k + j : n - k + j, j - 1] for j in range(1, k + 1)]))
    return {
        "E-A": float(tp[valid].mean()),
        "E-B": float(tp[retained].mean()),
        "E-C": float(tp[retained].mean()),
        "E-D": float(tp[retained].mean()),
        "E-E-hour": float(tp[valid].mean()),
        "E-E-period": float(tp[hours > length].mean()) if eligible else None,
        "E-F": float(np.average(tp[valid], weights=weight[valid])),
        "E-G": tau_0,
        "E-H": float(t1[inside, layout.epoch_position[inside] - 1].mean()) if eligible else None,
        "ref_tau_0": tau_0,
        "ref_tau_p": float(tp[valid].mean()),
        "ref_tau_1": ref_1,
    }


def fit_baseline(utc: pd.DatetimeIndex, load) -> np.ndarray:
    """The 168 means of log load by Europe/Berlin hour of week."""
    y = np.log(np.asarray(load, dtype=float))
    how = hour_of_week(utc)
    if (np.bincount(how, minlength=168) == 0).any():
        raise ValueError("the series leaves an hour-of-week cell empty")
    return np.array([y[how == c].mean() for c in range(168)])


def baseline_hour_of_week(utc: pd.DatetimeIndex, h) -> np.ndarray:
    return np.asarray(h)[hour_of_week(utc)]


def exposure_columns(a, layout: EpochLayout, k: int) -> dict:
    """Window and run summaries of the assignment history of every hour."""
    a = np.asarray(a, dtype=int)
    n = len(a)
    win = k + 1
    csum = np.concatenate(([0], np.cumsum(a)))
    treated = np.zeros(n, dtype=int)
    treated[win - 1 :] = csum[win:] - csum[: n - win + 1]
    valid = np.arange(n) >= k
    runs = np.ones(n, dtype=int)
    for i in range(1, n):
        if a[i] == a[i - 1]:
            runs[i] = runs[i - 1] + 1
    prev_run = np.zeros(n, dtype=int)
    prev_run[1:] = np.minimum(runs[:-1], k) * np.where(a[:-1] == 1, 1, -1)
    return {
        "window_treated": valid & (treated == win),
        "window_control": valid & (treated == 0),
        "window_epochs": _window_epochs(layout, k),
        "prev_run": prev_run,
    }


def _round_floats(value):
    """Round every float to 10 significant digits, so that two platforms write the same bytes."""
    if isinstance(value, float):
        return float(f"{value:.10g}") + 0.0
    if isinstance(value, dict):
        return {key: _round_floats(v) for key, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_round_floats(v) for v in value]
    return value


def simulate_switchback_load(
    config: SwitchbackConfig, seed, *, utc, load, h, source, series_seed=None
) -> tuple[pd.DataFrame, dict]:
    """The assignment, the intervened series, the exposure columns and the manifest of truths."""
    load = np.asarray(load, dtype=float)
    if len(utc) != len(load):
        raise ValueError("utc and load must have the same length")
    cfg = {"delta": config.delta, "rho": config.rho, "k": config.k, "gamma": config.gamma}
    assignment = epoch_assign(len(load), config.L, seed)
    layout, a = assignment.layout, assignment.a
    x = apply_intervention(load, a, **cfg)
    y = np.log(x)
    hh = baseline_hour_of_week(utc, h)
    frame = pd.DataFrame(
        {
            "utc_timestamp": np.asarray(utc.strftime(STAMP_FORMAT)),
            "hour": np.arange(1, len(load) + 1),
            "load": load,
            "epoch_id": layout.epoch_id,
            "epoch_position": layout.epoch_position,
            "a": a,
            "x": x,
            "y": y,
            "h": hh,
            "r": y - hh,
            **exposure_columns(a, layout, config.k),
            "source": source,
        }
    )
    if isinstance(seed, np.random.SeedSequence):
        seed_out = {"entropy": seed.entropy, "spawn_key": list(seed.spawn_key)}
    else:
        seed_out = int(seed)
    if source == "opsd":
        series_seed = None
    elif series_seed is None:
        series_seed = SURROGATE_SEED
    manifest = {
        "case": "case03",
        "source": source,
        "intervention": "simulated",
        "config": asdict(config),
        "seed": seed_out,
        "seed_role": "assignment",
        "series_seed": series_seed,
        "hours": len(load),
        "n_epochs": layout.n_epochs,
        "treated_epochs": int(assignment.coins.sum()),
        "treated_hours": int(a.sum()),
        "truths": {str(w): estimator_truths(load, layout, w=w, **cfg) for w in config.washouts},
        "columns": list(frame.columns),
    }
    return frame, _round_floats(manifest)


def write_switchback(folder: Path, frame: pd.DataFrame, manifest: dict) -> None:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    frame.to_csv(folder / "switchback.csv", index=False, lineterminator="\n", float_format="%.10g")
    text = json.dumps(manifest, indent=2, allow_nan=False) + "\n"
    (folder / "switchback_manifest.json").write_text(text, encoding="utf-8", newline="\n")


def _read_slice(root: Path) -> tuple[pd.DatetimeIndex, np.ndarray]:
    slice_path, manifest_path = root / SLICE_2019_RELPATH, root / MANIFEST_2019_RELPATH
    for rel, path in ((SLICE_2019_RELPATH, slice_path), (MANIFEST_2019_RELPATH, manifest_path)):
        if not path.is_file():
            raise SliceUnavailable(f"{rel.as_posix()} is missing")
    info = json.loads(manifest_path.read_text(encoding="utf-8"))
    if info.get("year") != 2019 or info.get("row_count") != 8760:
        raise SliceUnavailable(
            f"{MANIFEST_2019_RELPATH.as_posix()} does not hold 2019 and 8760 rows"
        )
    if info.get("slice_sha256") != hashlib.sha256(slice_path.read_bytes()).hexdigest():
        raise SliceUnavailable(
            f"{MANIFEST_2019_RELPATH.as_posix()} slice_sha256 differs from the slice"
        )
    raw = pd.read_csv(slice_path, usecols=["utc_timestamp", LOAD_COLUMN])
    utc = pd.DatetimeIndex(pd.to_datetime(raw["utc_timestamp"], utc=True))
    load = raw[LOAD_COLUMN].to_numpy(dtype=float)
    if len(raw) != 8760 or not np.isfinite(load).all() or (load <= 0).any():
        raise SliceUnavailable(
            f"{SLICE_2019_RELPATH.as_posix()} is not 8,760 positive finite loads"
        )
    if (utc[1:] - utc[:-1] != pd.Timedelta(hours=1)).any():
        raise ValueError(f"{SLICE_2019_RELPATH.as_posix()} is not consecutive hourly stamps")
    return utc, load


def load_series(root, *, synthetic: bool, seed=None):
    """(utc, load, h, source) of the surrogate series or of the fetched 2019 slice."""
    root = Path(root)
    if seed is not None and not synthetic:
        raise SliceUnavailable("abf simulate case03 takes --seed only with --synthetic")
    series = None if synthetic else _read_slice(root)
    try:
        params = load_params(root / PARAMS_RELPATH)
    except ValueError as exc:
        raise ValueError(f"{PARAMS_RELPATH.as_posix()}: {exc}") from exc
    h = np.asarray(params["h"], dtype=float)
    if series is not None:
        return series[0], series[1], h, "opsd"
    frame = simulate_load(params, seed=SURROGATE_SEED if seed is None else seed)
    utc = pd.DatetimeIndex(pd.to_datetime(frame["utc_timestamp"], utc=True))
    return utc, frame["load"].to_numpy(dtype=float), h, "simulated"


def cmd_simulate(root, seed, *, synthetic: bool) -> int:
    """`abf simulate case03`: write the switchback frame and its manifest of truths."""
    root = Path(root)
    if seed is not None and not synthetic:
        print("abf simulate case03 takes --seed only with --synthetic", file=sys.stderr)
        return 2
    config = SwitchbackConfig()
    folder = "data/generated/case03_synthetic" if synthetic else "data/generated/case03"
    try:
        utc, load, h, source = load_series(root, synthetic=synthetic, seed=seed)
        series_seed = (SURROGATE_SEED if seed is None else seed) if synthetic else None
        frame, manifest = simulate_switchback_load(
            config, CASE_SEED, utc=utc, load=load, h=h, source=source, series_seed=series_seed
        )
        write_switchback(root / folder, frame, manifest)
    except SliceUnavailable as exc:
        print(
            "abf simulate case03 needs the fetched 2019 slice: run scripts/fetch_opsd.py with "
            "--year 2019 and --manifest data/manifests/case03_2019.json, or pass --synthetic",
            file=sys.stderr,
        )
        print(f"failed check: {exc}", file=sys.stderr)
        return 2
    except (ValueError, OSError) as exc:
        print(f"abf simulate case03: {exc}", file=sys.stderr)
        return 1
    t = manifest["truths"]["0"]
    shown = {key: "n/a" if t[key] is None else f"{t[key]:.6f}" for key in ("E-B", "E-G", "E-H")}
    print(
        f"case03: switchback source={source} L={config.L} k={config.k} delta={config.delta:g} "
        f"rho={config.rho:g} seed={CASE_SEED} epochs={manifest['n_epochs']} "
        f"treated_epochs={manifest['treated_epochs']} wrote {folder}/ (hours={manifest['hours']:,})"
    )
    print(
        f"truths at w=0: E-B {shown['E-B']}, E-G {shown['E-G']}, E-H {shown['E-H']} "
        "(log scale, simulated intervention)"
    )
    print(f"switchback manifest: {folder}/switchback_manifest.json")
    return 0
