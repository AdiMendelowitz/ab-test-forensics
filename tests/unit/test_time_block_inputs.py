"""Input contracts of the Case 03 time-block estimators: bad input raises or gives no bound."""

from __future__ import annotations

import numpy as np
import pytest

from abforensics.inference import time_block as tb
from abforensics.simulation.switchback_load import epoch_assign, epoch_layout

LAYOUT = epoch_layout(48, 4)
ARRAYS = {
    "y": np.random.default_rng(1).normal(0.0, 1.0, 48),
    "a": epoch_assign(48, 4, 2).a.astype(float),
    "epoch_id": LAYOUT.epoch_id,
    "epoch_position": LAYOUT.epoch_position,
}


def _exact(y, epoch_id, **kw):
    ss = np.random.SeedSequence(3)
    kw = {"k": 2, "resolution": "hour", "L": 4, "observed_abs": 1.0, **kw}
    return tb.ht_exact_test(y, epoch_id, seed_sequence=ss, R=19, **kw)


CALLS = {
    "epoch_difference": (("y", "a", "epoch_id", "epoch_position"), tb.epoch_difference),
    "hac_difference": (
        ("y", "a", "epoch_position"),
        lambda *v: tb.hac_difference(*v, bandwidth=4),
    ),
    "lag_p_effect": (
        ("y", "a", "epoch_id"),
        lambda *v: tb.lag_p_effect(*v, k=4, resolution="hour", L=4),
    ),
    "ht_exact_test": (("y", "epoch_id"), _exact),
    "exposure_contrast": (
        ("y", "a", "epoch_id", "epoch_position"),
        lambda *v: tb.exposure_contrast(*v, k=1, contrast="hajek", variance="welch"),
    ),
}


@pytest.mark.parametrize("bad", [np.nan, np.inf])
@pytest.mark.parametrize(
    ("function", "argument"), [(f, a) for f, (args, _) in CALLS.items() for a in args]
)
def test_non_finite_input_raises(function: str, argument: str, bad: float) -> None:
    names, call = CALLS[function]
    values = [ARRAYS[n].copy() for n in names]
    values[names.index(argument)] = values[names.index(argument)].astype(float)
    values[names.index(argument)][5] = bad
    with pytest.raises(ValueError, match=f"argument '{argument}' has 1 non-finite"):
        call(*values)


@pytest.mark.parametrize("function", CALLS)
def test_unequal_length_and_two_dimensions_raise(function: str) -> None:
    names, call = CALLS[function]
    values = [ARRAYS[n] for n in names]
    with pytest.raises(ValueError, match="one-dimensional and of equal length"):
        call(values[0][:-1], *values[1:])
    with pytest.raises(ValueError, match="one-dimensional and of equal length"):
        call(values[0].reshape(2, -1), *values[1:])


def test_one_dependent_hajek_needs_k_at_most_the_shortest_epoch() -> None:
    layout = epoch_layout(240, 2)
    y = np.random.default_rng(4).normal(0.0, 1.0, 240)
    a = epoch_assign(240, 2, 5).a
    args = (y, a, layout.epoch_id, layout.epoch_position)
    kw = {"contrast": "hajek", "variance": "one_dependent"}
    with pytest.raises(ValueError, match="k <= L"):
        tb.exposure_contrast(*args, k=4, **kw)
    assert tb.exposure_contrast(*args, k=2, **kw).estimate is not None


@pytest.mark.parametrize("length", [1, 2, 4, 6, 12])
@pytest.mark.parametrize("hours", [48, 72, 96])
def test_design_epoch_ids_match_the_layout(hours: int, length: int) -> None:
    ids = tb._design_epoch_ids(hours, length)
    np.testing.assert_array_equal(ids, epoch_layout(hours, length).epoch_id)


@pytest.mark.parametrize(("resolution", "k"), [("hour", 4), ("period", 2)])
def test_bound_needs_the_design_schedule(resolution: str, k: int) -> None:
    y, a = ARRAYS["y"], ARRAYS["a"]
    kw = {"k": k, "resolution": resolution, "L": 4}
    assert tb.lag_p_effect(y, a, LAYOUT.epoch_id, **kw).variance is not None
    r = tb.lag_p_effect(y, a, np.arange(48) // 4, **kw)
    assert r.variance is None
    assert "does not follow it" in r.notes[0]


@pytest.mark.parametrize("step", [2, -1])
def test_skipped_or_falling_epoch_ids_raise(step: int) -> None:
    ids = np.repeat(np.arange(24), 2) * step + 100
    with pytest.raises(ValueError, match="steps of 0 or 1"):
        _exact(ARRAYS["y"], ids)
    with pytest.raises(ValueError, match="steps of 0 or 1"):
        tb.lag_p_effect(ARRAYS["y"], ARRAYS["a"], ids, k=2, resolution="hour", L=4)
