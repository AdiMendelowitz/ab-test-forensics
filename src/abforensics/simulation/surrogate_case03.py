"""Case 03 surrogate: an hour-of-week profile of log load plus an AR residual.

It is fitted on the 2018 German load slice and used as a smoke fixture, so that a fresh clone
runs with no download. The parameters are committed and checked by hash before every use.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

PARAMS_RELPATH = Path("data/surrogate/case03_2018.json")
PARAMS_CANONICAL_SHA256 = "ff7f2ed7c629803ef36965d7599e1a9ca98dcb304ba07222cf66f42ac0becf20"
SURROGATE_SEED = 779691570
BURN_IN_HOURS = 2000
START_UTC = "2019-01-01T00:00:00Z"
HOURS = 8760
SLICE_RELPATH = Path("data/raw/opsd/opsd_de_load_2018.csv")
LOAD_COLUMN = "DE_load_actual_entsoe_transparency"
ACF_LAGS = (24, 168)
FIT_FIRST_ROW = 200


def canonical_sha256(params: dict) -> str:
    text = json.dumps(params, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_params(path: Path) -> dict:
    params = json.loads(Path(path).read_text(encoding="utf-8"))
    found = canonical_sha256(params)
    if found != PARAMS_CANONICAL_SHA256:
        raise ValueError(f"surrogate parameters hash {found}, expected {PARAMS_CANONICAL_SHA256}")
    ok = params["p"] == len(params["coefficients"]) == 74
    if not (ok and len(params["h"]) == 168 and params["residual_sd"] > 0):
        raise ValueError("surrogate parameters have the wrong shape")
    return params


def hour_of_week(utc: pd.DatetimeIndex) -> np.ndarray:
    """Europe/Berlin local hour of week (Monday 00:00 local = 0) of each UTC stamp."""
    if utc.tz is None or str(utc.tz) != "UTC":
        raise ValueError("hour_of_week needs a tz-aware UTC index")
    local = utc.tz_convert("Europe/Berlin")
    return np.asarray(local.day_of_week * 24 + local.hour, dtype=int)


def simulate_residual(params: dict, hours: int, burn_in: int, rng: np.random.Generator):
    """AR(p) residual series. The first p values stay zero, so the recursion runs burn_in - p
    steps before the kept series; at the fit's spectral radius 0.9969 the start's carry-over is
    about 0.9969 ** 1926 = 0.0025 of its size."""
    if burn_in < 2000:
        raise ValueError("burn_in must be at least 2000")
    coef = np.asarray(params["coefficients"], dtype=float)
    p = len(coef)
    e = rng.normal(0.0, params["residual_sd"], size=burn_in + hours)
    r = np.zeros(burn_in + hours)
    for t in range(p, burn_in + hours):
        r[t] = params["intercept"] + coef @ r[t - p : t][::-1] + e[t]
    return r[burn_in:]


def simulate_load(
    params: dict,
    *,
    seed: int = SURROGATE_SEED,
    burn_in: int = BURN_IN_HOURS,
    start: str = START_UTC,
    hours: int = HOURS,
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    index = pd.date_range(start, periods=hours, freq="h", tz="UTC")
    how = hour_of_week(index)
    resid = simulate_residual(params, hours, burn_in, rng)
    load = np.exp(np.asarray(params["h"])[how] + resid)
    return pd.DataFrame(
        {
            "utc_timestamp": index.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "load": load,
            "hour_of_week": how,
            "source": "simulated",
        }
    )


def fit_residual_acf(slice_csv: Path, params: dict, expected_sha256: str) -> dict | None:
    """Autocorrelation of the fit's residuals at lags 24 and 168, or None without the slice.

    Least-squares residuals are orthogonal to lags 1 to 74, so the lag-24 value is small but
    not exactly zero (it also involves lags 75 to 98); the lag-168 value is the informative one."""
    slice_csv = Path(slice_csv)
    if not slice_csv.is_file():
        return None
    if hashlib.sha256(slice_csv.read_bytes()).hexdigest() != expected_sha256:
        return None
    raw = pd.read_csv(slice_csv, usecols=["utc_timestamp", LOAD_COLUMN])
    index = pd.DatetimeIndex(pd.to_datetime(raw["utc_timestamp"], utc=True))
    r = (
        np.log(raw[LOAD_COLUMN].to_numpy(dtype=float))
        - np.asarray(params["h"])[hour_of_week(index)]
    )
    coef = np.asarray(params["coefficients"], dtype=float)
    p = len(coef)
    start = FIT_FIRST_ROW
    u = np.array(
        [r[t] - params["intercept"] - coef @ r[t - p : t][::-1] for t in range(start, len(r))]
    )
    d = u - u.mean()
    out = {f"lag_{lag}": float((d[lag:] * d[:-lag]).sum() / (d**2).sum()) for lag in ACF_LAGS}
    out["n"] = int(len(u))
    return out


def write_synthetic(root: Path, seed: int) -> dict:
    root = Path(root)
    params = load_params(root / PARAMS_RELPATH)
    frame = simulate_load(params, seed=seed)
    out = root / "data/generated/case03_synthetic"
    out.mkdir(parents=True, exist_ok=True)
    frame.to_csv(out / "load_2019.csv", index=False, lineterminator="\n", float_format="%.10g")
    manifest = {
        "source": "simulated",
        "generator": "surrogate_case03",
        "params_path": PARAMS_RELPATH.as_posix(),
        "params_canonical_sha256": canonical_sha256(params),
        "p": params["p"],
        "seed": seed,
        "burn_in_hours": BURN_IN_HOURS,
        "start_utc": START_UTC,
        "hours": HOURS,
        "rows": len(frame),
        "columns": list(frame.columns),
        "residual_acf": fit_residual_acf(root / SLICE_RELPATH, params, params["source"]["sha256"]),
    }
    text = json.dumps(manifest, indent=2) + "\n"
    (out / "manifest.json").write_text(text, encoding="utf-8", newline="\n")
    return manifest
