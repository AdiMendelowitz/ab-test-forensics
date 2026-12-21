"""Build the small units that the golden test compares, and write them as fixture tables.

Each unit is a few replicates of one case, run through the same public functions as the full
operating-characteristic runs: Case 01 through ``operating_characteristics.simulate_replicates``,
Case 02 through ``oc_case02.evaluate_replicate`` on a small synthetic base, Case 03 through
``oc_case03.evaluate_replicate`` on the surrogate series (or the fetched 2019 slice). Seeds are
read from the committed ``results/<case>/oc_meta.json`` files and the case configurations; no
result is typed here.

    uv run --locked python scripts/make_golden_fixtures.py --write [--opsd]

writes ``tests/golden/*.csv`` once and refuses to overwrite a file. The test in
``tests/unit/test_golden.py`` imports the builders from this file.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import io
import json
import sys
from pathlib import Path

import pandas as pd
import yaml

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "tests" / "golden"
CASE02_CONFIG = Path("case_studies/02_metric_that_told_two_stories/config.yaml")
OPSD_SLICE = Path("data/raw/opsd/opsd_de_load_2019.csv")
FIXTURES = {
    "case01": "case01_scenario_d.csv",
    "case02": "case02_scenarios_a_d.csv",
    "case03_simulated": "case03_simulated_L6.csv",
    "case03_opsd": "case03_opsd_2019_L6.csv",
}
KEY_FIELDS = ("cell", "k", "w", "delta", "rho", "outcome", "estimator", "method")
FORBIDDEN_COLUMNS = ("user_id", "article_id", "draw_id")
MAX_ROWS = 1000
CASE01_REPLICATES = 4
CASE02_REPLICATES = 4
CASE03_REPLICATES = 3


def _meta(root: Path, case: str) -> dict:
    return json.loads((root / "results" / case / "oc_meta.json").read_text(encoding="utf-8"))


def case01_unit(root: Path = ROOT) -> pd.DataFrame:
    """Scenario D of Case 01 on a few replicates, every estimator."""
    from abforensics.cli import load_config
    from abforensics.simulation.operating_characteristics import (
        Variant,
        scenario_config,
        simulate_replicates,
    )

    config = load_config(root, "case01")
    oc = config["operating_characteristics"]
    seed = int(_meta(root, "case01")["seed"])
    assert seed == int(oc["seed"]), "oc_meta.json and the configuration disagree on the seed"
    lift = float(oc.get("scenario_lift", config["true_relative_lift"]))
    loss = float(config["incident"]["scan_loss_probability"])
    affects = str(config["incident"]["affects_arm"])
    cfg = scenario_config(config, lift=lift)
    return simulate_replicates(cfg, [Variant("D", loss, affects)], CASE01_REPLICATES, seed)


def case02_unit(root: Path = ROOT) -> pd.DataFrame:
    """Scenarios A and D of Case 02 on a small synthetic base, replicates 0 to 3."""
    from abforensics.simulation import oc_case02
    from abforensics.simulation import ranking_incident as ri

    config = copy.deepcopy(yaml.safe_load((root / CASE02_CONFIG).read_text(encoding="utf-8")))
    config["design"]["total_draws"] = 4000
    config["design"]["contrast_total_draws"] = 3000
    rule = config["decision_rule"]
    oc_seed = int(_meta(root, "case02")["oc_seed"])
    base = ri.make_synthetic_base(300, seed=3)
    specs = oc_case02.scenario_specs(config)
    g = ri.guardrail_multipliers(base, specs["A"].prm)
    rows: list[dict] = []
    for scenario in ("A", "D"):
        for r in range(CASE02_REPLICATES):
            rows.extend(
                oc_case02.evaluate_replicate(
                    base,
                    g,
                    specs[scenario],
                    r,
                    oc_seed,
                    ship_margin=rule["ship_if_lower_bound_above_relative"],
                    guardrail_margin=rule["guardrails"]["negative_feedback_max_increase_relative"],
                    reread_margin=rule["sensitivity_reread_margin_relative"],
                    bootstrap=True,
                    resamples=20,
                )
            )
    return pd.DataFrame(rows)


def case03_unit(root: Path = ROOT, source: str = "simulated") -> pd.DataFrame:
    """One row per replicate and key of Case 03 at L = 6, on the surrogate or the 2019 slice."""
    from abforensics.simulation import oc_case03
    from abforensics.simulation import surrogate_case03 as sc
    from abforensics.simulation import switchback_load as sl

    if source not in ("simulated", "opsd"):
        raise ValueError(f"source must be 'simulated' or 'opsd', not {source!r}")
    synthetic = source == "simulated"
    utc, load, h, origin = sl.load_series(root, synthetic=synthetic)
    name, series_seed = ("simulated", sc.SURROGATE_SEED) if synthetic else ("opsd_2019", None)
    series = oc_case03.Series(
        name, load, sl.baseline_hour_of_week(utc, h), "main", series_seed, origin
    )
    cfg = sl.SwitchbackConfig()
    cell = (cfg.k, cfg.delta, cfg.rho)
    grid = oc_case03.Grid((cfg.L,), (cfg.k,), cfg.washouts, (cfg.delta,), (cfg.rho,), cell)
    settings = oc_case03.Settings(
        replicates=CASE03_REPLICATES, exact_replicates=1, resamples=19, min_qualifying=30
    )
    ctx = oc_case03.make_context(series, cfg.L, grid, settings, sl.OC_SEED)
    rows = []
    for rep in range(CASE03_REPLICATES):
        out = oc_case03.evaluate_replicate(ctx, rep)
        for i, key in enumerate(ctx.keys):
            row = {"rep": rep, **dict(zip(KEY_FIELDS, key, strict=True))}
            row.update({field: out[field][i].item() for field in oc_case03.FIELDS})
            rows.append(row)
    return pd.DataFrame(rows)


def csv_text(frame: pd.DataFrame) -> str:
    """The fixture text: LF line ends, full float precision, NaN as an empty field."""
    return frame.to_csv(index=False, lineterminator="\n")


def check_shape(name: str, frame: pd.DataFrame) -> None:
    """The per-user data guard of the test suite: no id columns, under 1,000 rows."""
    bad = [c for c in FORBIDDEN_COLUMNS if c in frame.columns]
    if bad or len(frame) >= MAX_ROWS:
        raise SystemExit(f"{name}: columns {bad} or {len(frame)} rows break the fixture limits")


def write_fixture(path: Path, frame: pd.DataFrame) -> tuple[int, str]:
    """Write one fixture, refusing to overwrite, and read it back exactly."""
    if path.exists():
        raise SystemExit(f"{path} exists; fixtures are written once")
    check_shape(path.name, frame)
    text = csv_text(frame)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    reread = pd.read_csv(path, float_precision="round_trip")
    expected = pd.read_csv(io.StringIO(text), float_precision="round_trip")
    pd.testing.assert_frame_equal(expected, reread, check_exact=True)
    data = path.read_bytes()
    return len(data), hashlib.md5(data).hexdigest()[:12]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--write", action="store_true", help="write the fixtures under tests/golden"
    )
    parser.add_argument("--opsd", action="store_true", help="also write the 2019 slice fixture")
    args = parser.parse_args(argv)
    if not args.write:
        parser.error("nothing to do: pass --write")
    GOLDEN.mkdir(parents=True, exist_ok=True)
    units = {
        "case01": lambda: case01_unit(),
        "case02": lambda: case02_unit(),
        "case03_simulated": lambda: case03_unit(ROOT, "simulated"),
    }
    if args.opsd:
        if not (ROOT / OPSD_SLICE).exists():
            raise SystemExit(f"{OPSD_SLICE} is absent")
        units["case03_opsd"] = lambda: case03_unit(ROOT, "opsd")
    for key, build in units.items():
        frame = build()
        size, digest = write_fixture(GOLDEN / FIXTURES[key], frame)
        print(f"{FIXTURES[key]}: rows={len(frame)} bytes={size} md5={digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
