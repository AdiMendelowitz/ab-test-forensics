"""The Monte Carlo standard errors the ``summarise`` docstring describes."""

from __future__ import annotations

import math

import pandas as pd

from abforensics.simulation.operating_characteristics import _mean, _rate


def test_standard_errors_with_fewer_than_two_defined_estimates() -> None:
    assert math.isnan(_mean(pd.Series([1.0]))["_mc_se"])
    assert _rate(pd.Series([True]))["_mc_se"] == 0.0
    assert math.isnan(_rate(pd.Series([], dtype=bool))["_mc_se"])
