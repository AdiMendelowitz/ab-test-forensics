"""Refit the Case 03 surrogate at the committed AR order on a 2018 slice and compare every
parameter with the committed file under one relative tolerance. It is the check a CI run uses to
show that the committed parameters come from the registered fit.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from abforensics.simulation.surrogate_case03 import (
    FIT_FIRST_ROW,
    PARAMS_RELPATH,
    hour_of_week,
    load_params,
)

TOL = 1e-9
ROOT = Path(__file__).resolve().parents[1]
TIMESTAMP_COLUMN = "utc_timestamp"
LOAD_COLUMN = "DE_load_actual_entsoe_transparency"


def fit_fixed_p(
    utc: pd.DatetimeIndex, load: np.ndarray, p: int, first_row: int = FIT_FIRST_ROW
) -> dict:
    y = np.log(np.asarray(load, dtype=float))
    how = hour_of_week(utc)
    h = np.array([y[how == k].mean() for k in range(168)])
    r = y - h[how]
    rows = np.arange(first_row, len(r))
    n = len(rows)
    x = np.column_stack([np.ones(n)] + [r[rows - k] for k in range(1, p + 1)])
    beta, _, rank, sv = np.linalg.lstsq(x, r[rows], rcond=None)
    rss = float(np.sum((r[rows] - x @ beta) ** 2))
    return {
        "n": n,
        "h": [float(v) for v in h],
        "p": p,
        "intercept": float(beta[0]),
        "coefficients": [float(v) for v in beta[1:]],
        "residual_sd": float(np.sqrt(rss / n)),
        "rank": int(rank),
        "cond": float(sv[0] / sv[-1]),
    }


def _family(fitted: list[float], committed: list[float], scales: list[float], tol: float) -> dict:
    scaled, absolute, failed = [], [], 0
    for a, b, s in zip(fitted, committed, scales, strict=True):
        d = abs(a - b)
        absolute.append(d)
        scaled.append(0.0 if a == b else (d / s if s > 0 else math.inf))
        failed += not (a == b or d <= tol * s)
    return {
        "max_scaled": max(scaled),
        "max_abs": max(absolute),
        "failed": failed,
        "count": len(scaled),
        "exact": all(a == b for a, b in zip(fitted, committed, strict=True)),
    }


def compare(fitted: dict, committed: dict, tol: float = TOL) -> dict:
    h, c = committed["h"], committed["coefficients"]
    s_ar = max(abs(v) for v in c)
    pairs = {
        "h": (fitted["h"], h, [abs(v) for v in h]),
        "ar": (
            [fitted["intercept"], *fitted["coefficients"]],
            [committed["intercept"], *c],
            [s_ar] * (len(c) + 1),
        ),
        "residual_sd": (
            [fitted["residual_sd"]],
            [committed["residual_sd"]],
            [abs(committed["residual_sd"])],
        ),
    }
    if fitted["n"] != committed["n"] or fitted["p"] != committed["p"]:
        bad = {"max_scaled": math.inf, "max_abs": math.inf, "exact": False}
        out = {k: bad | {"failed": len(v[1]), "count": len(v[1])} for k, v in pairs.items()}
    else:
        out = {k: _family(*v, tol) for k, v in pairs.items()}
    out["agree"] = all(out[k]["failed"] == 0 for k in pairs)
    out["bit_identical"] = all(out[k]["exact"] for k in pairs)
    return out


def slice_frame(path: Path) -> tuple[pd.DatetimeIndex, np.ndarray]:
    frame = pd.read_csv(path, usecols=[TIMESTAMP_COLUMN, LOAD_COLUMN])
    utc = pd.DatetimeIndex(pd.to_datetime(frame[TIMESTAMP_COLUMN], utc=True))
    return utc, frame[LOAD_COLUMN].to_numpy(dtype=float)


def _refusal(options: argparse.Namespace) -> tuple[str | None, dict | None]:
    try:
        manifest = json.loads(Path(options.manifest).read_text(encoding="utf-8"))
        found = hashlib.sha256(Path(options.slice).read_bytes()).hexdigest()
        if found != manifest["slice_sha256"]:
            return "slice sha256 differs from the manifest slice_sha256", None
        if options.fetched_manifest:
            fetched = json.loads(Path(options.fetched_manifest).read_text(encoding="utf-8"))
            for key in ("source_sha256", "slice_sha256"):
                if fetched.get(key) != manifest[key]:
                    return f"fetched manifest {key} differs from the manifest", None
        return None, load_params(Path(options.params))
    except (OSError, ValueError, KeyError) as error:
        return f"{type(error).__name__}: {error}", None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--slice", required=True)
    parser.add_argument("--manifest", default=str(ROOT / "data/manifests/case03.json"))
    parser.add_argument("--fetched-manifest")
    parser.add_argument("--params", default=str(ROOT / PARAMS_RELPATH))
    options = parser.parse_args(argv)
    reason, committed = _refusal(options)
    if reason:
        print(f"FIT RESULT: REFUSED {reason}")
        return 2
    utc, load = slice_frame(Path(options.slice))
    fitted = fit_fixed_p(utc, load, committed["p"])
    result = compare(fitted, committed)
    print(f"FIT COND rank={fitted['rank']} cond={fitted['cond']:.3e}")
    families = [result[k] for k in ("h", "ar", "residual_sd")]
    for name, f in zip(("h", "ar", "residual_sd"), families, strict=True):
        print(
            f"FAMILY {name} count={f['count']} failed={f['failed']} "
            f"max_scaled={f['max_scaled']:.3e} max_abs={f['max_abs']:.3e}"
        )
    head = f"p={fitted['p']} n={fitted['n']} tol={TOL:g}"
    if result["agree"]:
        print(f"FIT RESULT: AGREE {head} bit_identical={result['bit_identical']}")
        return 0
    print(f"FIT RESULT: DISAGREE {head} failed={sum(f['failed'] for f in families)}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
