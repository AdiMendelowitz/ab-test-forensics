"""The Case 02 run gives the same truths and replicate rows at any worker count."""

from pathlib import Path

import pandas as pd
import pytest

from abforensics.simulation import oc_case02 as oc
from abforensics.simulation import ranking_incident as ri

from .test_oc_case02 import config  # noqa: F401  (the reduced config fixture)

RAW = Path(__file__).resolve().parents[2] / "data" / "raw" / "ebnerd_small"


@pytest.mark.slow
@pytest.mark.skipif(not (RAW / "articles.parquet").exists(), reason="EB-NeRD raw data is absent")
def test_truths_and_rows_equal_across_worker_counts(config, tmp_path):  # noqa: F811
    base = ri.load_base(RAW)
    for workers in (1, 2):
        oc.run_oc_case02(
            config,
            base,
            replicates=2,
            oc_seed=20261003,
            workers=workers,
            out_dir=tmp_path / str(workers),
            raw_dir=RAW,
        )
    one, two = tmp_path / "1", tmp_path / "2"
    assert (one / "oc_truths.csv").read_bytes() == (two / "oc_truths.csv").read_bytes()
    pd.testing.assert_frame_equal(
        pd.read_parquet(one / "oc_replicates.parquet"),
        pd.read_parquet(two / "oc_replicates.parquet"),
        check_exact=True,
    )
