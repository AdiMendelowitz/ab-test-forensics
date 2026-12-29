"""Generator of the Case 04 daily panel. All data are simulated.

For user i on day t (1 to 14):
Y_it = alpha_i + A sin(2 pi t / 7) + a_i delta_t + h_(a_i,t) + u_(i, t mod 7) + e_it,
with e a stationary AR(1) within user. Assignment is complete randomisation at the user. The
arm-by-day shocks h and the user-by-weekday effects u are zero in the baseline.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from abforensics.inference.daily_trend import DAYS, S, c, estimands
from abforensics.simulation.assembly_incident import content_sha256

# size of each shape's truth in the manifest; the sensitivity sizes are not yet settled
_SIZES = {
    "null": 0.0,
    "linear": 1.0,
    "concave2": 1.0,
    "concave3": 1.0,
    "changepoint": 1.0,
    "decay": 1.0,
    "weekday": 1.0,
    "constant": 0.2,
    "ushape": 0.2,
}


@dataclass(frozen=True)
class DailyPanelConfig:
    users: int
    sigma_u2: float
    sigma_e2: float
    phi: float
    weekly_amplitude: float
    buckets: int
    sigma_h2: float = 0.0
    tau2: float = 0.0

    def __post_init__(self):
        if self.users < 4 or self.users % 2:
            raise ValueError("users must be even and at least 4")
        for name in ("sigma_u2", "sigma_e2", "sigma_h2", "tau2"):
            if not getattr(self, name) >= 0:
                raise ValueError(f"{name} must not be negative")
        if not abs(self.phi) < 1:
            raise ValueError("phi must lie in (-1, 1)")
        if self.buckets < 1:
            raise ValueError("buckets must be at least 1")


def true_effect(shape: str, size: float) -> np.ndarray:
    """The 14 true daily effects of a scenario shape."""
    t = np.arange(1, DAYS + 1)
    step = (t - 1) / (DAYS - 1)
    shapes = {
        "null": lambda: np.zeros(DAYS),
        "linear": lambda: size * step,
        "concave2": lambda: size * step ** (1 / 2),
        "concave3": lambda: size * step ** (1 / 3),
        "changepoint": lambda: size * (t >= 8),
        "decay": lambda: size * np.exp(-(t - 1) / 3),
        "weekday": lambda: size * np.sin(2 * np.pi * t / 7),
        "constant": lambda: np.full(DAYS, float(size)),
        "ushape": lambda: size / 42 * (c**2 - S / DAYS),
    }
    if shape not in shapes:
        raise ValueError(f"unknown shape {shape!r}")
    return np.asarray(shapes[shape](), dtype=float)


def bucket_of(user_id: int, buckets: int) -> int:
    """A fixed hash bucket of the user id; it never sees the assignment."""
    digest = hashlib.sha256(str(int(user_id)).encode("ascii")).digest()
    return int.from_bytes(digest[:8], "big") % buckets


def simulate_daily_panel(config: DailyPanelConfig, seed, *, delta=None) -> pd.DataFrame:
    """One simulated panel, sorted by user_id then day; ``seed`` is an int or SeedSequence.

    A SeedSequence is not advanced, so spawning another stream from the same one would repeat
    a stream used here: split it first.
    """
    n = config.users
    delta = np.zeros(DAYS) if delta is None else np.asarray(delta, dtype=float)
    if delta.shape != (DAYS,) or not np.isfinite(delta).all():
        raise ValueError(f"delta must have {DAYS} finite values")
    if isinstance(seed, np.random.SeedSequence):
        # a fresh copy, so that spawning does not advance the caller's sequence
        sequence = np.random.SeedSequence(seed.entropy, spawn_key=seed.spawn_key)
    else:
        sequence = np.random.SeedSequence(seed)
    assignment, users, noise, shocks, weekdays = (
        np.random.default_rng(child) for child in sequence.spawn(5)
    )
    a = assignment.permutation(np.repeat([1, 0], n // 2))
    alpha = np.sqrt(config.sigma_u2) * users.standard_normal(n)
    z = noise.standard_normal((n, DAYS))
    e = np.empty((n, DAYS))
    e[:, 0] = np.sqrt(config.sigma_e2) * z[:, 0]
    innovation = np.sqrt(config.sigma_e2 * (1 - config.phi**2))
    for k in range(1, DAYS):
        e[:, k] = config.phi * e[:, k - 1] + innovation * z[:, k]
    h = np.sqrt(config.sigma_h2) * shocks.standard_normal((2, DAYS))
    u = np.sqrt(config.tau2) * weekdays.standard_normal((n, 7))
    t = np.arange(1, DAYS + 1)
    y = (
        alpha[:, None]
        + config.weekly_amplitude * np.sin(2 * np.pi * t / 7)
        + a[:, None] * delta
        + h[a]
        + u[:, t % 7]
        + e
    )
    buckets = [bucket_of(i, config.buckets) for i in range(n)]
    return pd.DataFrame(
        {
            "user_id": np.repeat(np.arange(n), DAYS),
            "bucket": np.repeat(buckets, DAYS),
            "day": np.tile(t, n),
            "a": np.repeat(a, DAYS),
            "y": y.ravel(),
        }
    )


def write_daily_panel(
    frame: pd.DataFrame, manifest: dict, generated_dir: Path, manifest_path: Path
) -> None:
    """Write the panel as Parquet and the manifest as JSON with LF line endings."""
    generated_dir.mkdir(parents=True, exist_ok=True)
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(generated_dir / "panel.parquet", index=False)
    text = json.dumps(manifest, indent=2, allow_nan=False) + "\n"
    manifest_path.write_text(text, encoding="utf-8", newline="\n")


def _truths() -> dict:
    """b0, b1 and L8 of every shape, to 10 significant digits."""
    out = {}
    for shape, size in _SIZES.items():
        values = estimands(true_effect(shape, size))
        # a truth that is zero by construction is stored as 0, not as rounding noise
        rounded = {k: 0.0 if abs(v) < 1e-12 else float(f"{v:.10g}") for k, v in values.items()}
        out[shape] = {"size": size, **rounded}
    return out


def cmd_simulate(root: Path, seed: int | None) -> int:
    from abforensics.cli import load_config

    config = load_config(root, "case04")
    seed = config["seed"] if seed is None else seed
    frame = simulate_daily_panel(DailyPanelConfig(**config["panel"]), seed)
    per_user = frame.drop_duplicates("user_id")
    treated = int(per_user["a"].sum())
    panel = "data/generated/case04/panel.parquet"
    manifest = {
        "case": "case04",
        "source": "simulated",
        "seed": seed,
        "config": config,
        "shape": "null",
        "arm_counts": {"control": len(per_user) - treated, "treated": treated},
        "buckets_occupied": int(per_user["bucket"].nunique()),
        "row_counts": {"panel": len(frame)},
        "columns": list(frame.columns),
        "files": {"panel": panel},
        "content_sha256": {"panel": content_sha256(frame)},
        "truths": _truths(),
    }
    manifest_path = root / "data" / "manifests" / "case04.json"
    write_daily_panel(frame, manifest, root / "data" / "generated" / "case04", manifest_path)
    print(
        f"case04: simulated panel, seed={seed} users={len(per_user)} days={DAYS} rows={len(frame)}"
    )
    print(f"wrote {panel} and data/manifests/case04.json")
    return 0
