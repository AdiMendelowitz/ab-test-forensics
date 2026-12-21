#!/usr/bin/env python3
"""Dark-mode figures and README animations for the three case studies.

Usage (repository root):
    uv run python scripts/build_readme_media.py --case {01,02,03,all} [--only dark|gif]

Dark figures re-run the drawing code of the light figures (copied from the notebook builders,
the Case 01 notebook source and the operating-characteristic plot functions) inside
``dark_style``, which changes colours only. Nothing here edits a committed figure, a notebook or
``src``. Existing target files are never overwritten: a case with any target present stops.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
C01 = ROOT / "case_studies" / "01_lost_logs_found_lift"
C02 = ROOT / "case_studies" / "02_metric_that_told_two_stories"
C03 = ROOT / "case_studies" / "03_when_time_becomes_the_unit"

# Simulation seeds: draws of secrets.randbits(32) on 2026-12-20 (rule H6), one per animation.
SEED_CASE01_GIF = 3832717510
SEED_CASE02_GIF = 3036528962

MAX_FRAMES = 60
MAX_FPS = 12
FPS = 10
HOLD_SECONDS = 2.0
MAX_GIF_BYTES = 4 * 1024 * 1024
CANVAS = (1440, 810)

LIGHT_INK = "#0b0b0b"  # the light palette ink, kept for text drawn on a coloured fill
BG, FG, GRID = "#0d1117", "#e6edf3", "#30363d"
DARK_PALETTE = {
    "ink": FG,
    "ink2": "#b1bac4",
    "muted": "#8b949e",
    "grid": GRID,
    "surface": BG,
    "threshold": "#b1bac4",
}
DARK_RC = {
    "figure.facecolor": BG,
    "axes.facecolor": BG,
    "savefig.facecolor": BG,
    "savefig.edgecolor": BG,
    "axes.edgecolor": FG,
    "axes.labelcolor": FG,
    "axes.titlecolor": FG,
    "text.color": FG,
    "xtick.color": FG,
    "ytick.color": FG,
    "grid.color": GRID,
}


class MissingInput(SystemExit):
    """A committed or generated input is absent: stop that figure set and say so."""


@contextlib.contextmanager
def dark_style(inherit: bool = True):
    """Dark colours for everything drawn inside the block, restored on exit.

    With ``inherit`` the shared ``apply_style()`` runs first (the light figures that call it);
    without it the matplotlib defaults are the base (Case 02 figures 1 to 3 never call it).
    ``PALETTE`` and ``apply_style`` are patched too, so reused plot functions that read them
    at call time draw dark as well; series hues (control, treatment, series3) are kept.
    """
    import matplotlib as mpl

    from abforensics.reporting import style

    saved_palette, saved_apply = dict(style.PALETTE), style.apply_style

    def apply_dark() -> None:
        if inherit:
            saved_apply()
        mpl.rcParams.update(DARK_RC)

    with mpl.rc_context():
        if not inherit:
            mpl.rcdefaults()
        style.PALETTE.update(DARK_PALETTE)
        style.apply_style = apply_dark
        apply_dark()
        try:
            yield
        finally:
            style.apply_style = saved_apply
            style.PALETTE.clear()
            style.PALETTE.update(saved_palette)


def write_gif(frames, path: Path, fps: int = FPS, hold: float = HOLD_SECONDS) -> dict:
    """Write RGB frames (arrays of 810 x 1440 x 3 for the real canvas) as a looping GIF.

    The last frame is held for ``hold`` seconds. Refuses more than 60 frames, more than 12
    frames per second, and a file over 4 MB (the file is removed in that case).
    """
    from PIL import Image

    if not 0 < len(frames) <= MAX_FRAMES:
        raise ValueError(f"{len(frames)} frames: at most {MAX_FRAMES} are allowed")
    if not 0 < fps <= MAX_FPS:
        raise ValueError(f"{fps} frames per second: at most {MAX_FPS} are allowed")
    # One palette from the last frame (it holds every colour of the earlier ones).
    reference = Image.fromarray(frames[-1]).quantize(colors=64, dither=Image.Dither.NONE)
    images = [
        Image.fromarray(f).quantize(palette=reference, dither=Image.Dither.NONE) for f in frames
    ]
    durations = [round(1000 / fps)] * len(images)
    durations[-1] = round(hold * 1000)
    path.parent.mkdir(parents=True, exist_ok=True)
    images[0].save(
        path, save_all=True, append_images=images[1:], duration=durations, loop=0, optimize=True
    )
    size = path.stat().st_size
    if size > MAX_GIF_BYTES:
        path.unlink()
        raise ValueError(f"{path.name} is {size} bytes, over the {MAX_GIF_BYTES} byte limit")
    return {"frames": len(images), "bytes": size}


def write_still(frame, path: Path) -> None:
    from PIL import Image

    Image.fromarray(frame).save(path)


# --------------------------------------------------------------------------------------------
# Case 01: dark figures
# --------------------------------------------------------------------------------------------

C01_FIGS = [
    "fig1_scan_gap_by_supply_line",
    "fig2_older_batch_share",
    "fig3_naive_vs_itt",
    "fig4_operating_characteristics",
]
C01_GIF = ["fig5_replicate_intervals.gif", "fig5_replicate_intervals_still.png"]


def _need(path: Path) -> Path:
    if not path.exists():
        raise MissingInput(f"input absent: {path}")
    return path


def case01_inputs() -> dict:
    """Tables and estimates the notebook cells 1 to 21 build, without side effects."""
    import pandas as pd
    import yaml

    from abforensics import difference_in_proportions, exposure_rate_by_segment
    from abforensics.simulation.assembly_incident import batch_below_check

    data = _need(ROOT / "data" / "generated" / "case01")
    config = yaml.safe_load((C01 / "config.yaml").read_text(encoding="utf-8"))
    names = ["products", "assignments", "scans", "packing_runs", "finished_products"]
    t = {n: pd.read_parquet(_need(data / f"{n}.parquet")) for n in names}
    products, assignments, scans = t["products"], t["assignments"], t["scans"]
    finished = t["finished_products"]
    t0 = assignments["assigned_at"].min().floor("D")
    window = pd.Timedelta(days=config["outcome_window_days"])
    max_delay = pd.Timedelta(hours=config["records_pipeline"]["arrival_delay_hours"]["max"])
    analysis_time = t0 + pd.Timedelta(days=config["days"]) + window + max_delay
    threshold = config["decision_rule"]["ship_if_lower_bound_above_relative"]
    scanned = assignments[assignments["product_id"].isin(scans["product_id"])]
    seg = exposure_rate_by_segment(
        assignments,
        scans,
        products,
        segment_cols=["supply_line", "batch"],
        user_col="product_id",
        treatment_arm="treatment",
        control_arm="control",
    )
    assigned_pop = assignments.merge(products, on="product_id")
    scanned_pop = scanned.merge(products, on="product_id")
    o_all = finished.merge(assignments[["product_id", "assigned_at"]], on="product_id")
    o = o_all[
        (o_all["finished_at"] >= o_all["assigned_at"])
        & (o_all["finished_at"] < o_all["assigned_at"] + window)
        & (o_all["received_at"] <= analysis_time)
    ]
    converters = set(o["product_id"])

    def counts(pop):
        out = {}
        for arm in ["treatment", "control"]:
            ids = pop.loc[pop["arm"] == arm, "product_id"]
            out[arm] = (int(ids.isin(converters).sum()), int(len(ids)))
        return out

    c_assigned, c_scanned = counts(assignments), counts(scanned)
    itt = difference_in_proportions(
        *c_assigned["treatment"],
        *c_assigned["control"],
        estimand="ITT difference in 7-day yield among eligible products",
        analysis_unit="product",
        population="routed",
    )
    naive = difference_in_proportions(
        *c_scanned["treatment"],
        *c_scanned["control"],
        estimand="difference in 7-day yield among products with a logged scan",
        analysis_unit="product",
        population="logged scans",
    )
    return {
        "seg": seg,
        "assigned_pop": assigned_pop,
        "scanned_pop": scanned_pop,
        "naive": naive,
        "itt": itt,
        "threshold": threshold,
        "batch_below_check": batch_below_check,
    }


def c01_fig1(seg, path: Path) -> None:
    """Notebook cell 10 (analysis.ipynb): scan-rate gap by supply line and component batch."""
    import matplotlib.pyplot as plt
    import pandas as pd

    from abforensics.reporting import BLUE_CMAP, PALETTE

    grid = (
        seg.table[seg.table["supply_line"] != "<all>"]
        .pivot(index="supply_line", columns="batch", values="gap")
        .reindex(index=["A", "B", "C"])
    )
    grid = grid[[c for c in ["1", "2", "3", "4", "5", "6", "untagged"] if c in grid.columns]]
    fig, ax = plt.subplots(figsize=(7.5, 2.6))
    mat = np.ma.masked_invalid(-grid.to_numpy(dtype=float))
    cmap = BLUE_CMAP.copy()
    cmap.set_bad(PALETTE["surface"])
    ax.imshow(mat, cmap=cmap, vmin=0, vmax=0.4, aspect="auto")
    grid = grid.rename(index={"A": "supply line A", "B": "supply line B", "C": "supply line C"})
    ax.set_xticks(range(grid.shape[1]), grid.columns)
    ax.set_yticks(range(grid.shape[0]), grid.index)
    ax.grid(False)
    for i in range(grid.shape[0]):
        for j in range(grid.shape[1]):
            v = grid.iat[i, j]
            if pd.notna(v):
                # Cell text is read against the cell fill, not the page, so it keeps light ink.
                ax.text(
                    j,
                    i,
                    f"{v:+.1%}" if abs(v) > 1e-9 else "0",
                    ha="center",
                    va="center",
                    fontsize=9,
                    color="white" if -v > 0.2 else LIGHT_INK,
                )
    ax.set_title("Scan rate gap, new station minus old station, by supply line and component batch")
    ax.set_xlabel("component batch")
    fig.savefig(path)
    plt.close(fig)


def c01_fig2(inp: dict, path: Path) -> None:
    """Notebook cell 15: share of products from the older component batch per arm."""
    import matplotlib.pyplot as plt
    import pandas as pd

    from abforensics.reporting import PALETTE

    below = inp["batch_below_check"]

    def share_ci(mask):
        p, n = mask.mean(), len(mask)
        return p, 1.96 * np.sqrt(p * (1 - p) / n)

    rows = []
    for pop_name, pop in [("assigned", inp["assigned_pop"]), ("exposed", inp["scanned_pop"])]:
        cell = (pop["supply_line"] == "A") & below(pop["batch"].to_numpy(), "4")
        for arm in ["control", "treatment"]:
            p, h = share_ci(cell[pop["arm"] == arm])
            rows.append((pop_name, arm, p, h))
    pts = pd.DataFrame(rows, columns=["population", "arm", "share", "half"])
    ypos = {
        ("assigned", "control"): 3.0,
        ("assigned", "treatment"): 2.4,
        ("exposed", "control"): 1.2,
        ("exposed", "treatment"): 0.6,
    }
    fig, ax = plt.subplots(figsize=(6.5, 2.8))
    for _, r in pts.iterrows():
        yy = ypos[(r["population"], r["arm"])]
        ax.errorbar(
            r["share"], yy, xerr=r["half"], fmt="o", color=PALETTE[r["arm"]], capsize=3, lw=1.5
        )
        ax.text(
            r["share"],
            yy + 0.17,
            f"{r['share']:.2%}",
            ha="center",
            fontsize=8.5,
            color=PALETTE["ink2"],
        )
    ax.set_yticks([2.7, 0.9], ["routed products", "products with a logged scan"])
    ax.set_ylim(0, 3.6)
    ax.xaxis.set_major_formatter(lambda v, _: f"{v:.1%}")
    ax.set_xlabel("share of products from the older component batch (fixed before routing)")
    ax.set_title("Balanced where routing happened, unbalanced where the analysis happened")
    names = {"control": "old station", "treatment": "new station"}
    ax.legend(
        handles=[
            plt.Line2D([], [], marker="o", color=PALETTE[a], ls="", label=names[a])
            for a in ["control", "treatment"]
        ],
        loc="lower right",
    )
    fig.savefig(path)
    plt.close(fig)


def c01_fig3(inp: dict, path: Path) -> None:
    """Notebook cell 22: relative lift on the two populations against the ship threshold."""
    import matplotlib.pyplot as plt

    from abforensics.reporting import PALETTE

    threshold = inp["threshold"]
    fig, ax = plt.subplots(figsize=(6.5, 2.4))
    for yy, r in enumerate([inp["naive"], inp["itt"]]):
        lo, hi = r.relative_confidence_interval
        ax.plot([lo, hi], [yy, yy], color=PALETTE["control"], lw=2)
        ax.plot(r.relative_lift, yy, "o", color=PALETTE["control"])
        ax.text(
            hi + 0.003,
            yy,
            f"{r.relative_lift:+.1%}  [{lo:+.2%}, {hi:+.2%}]",
            va="center",
            fontsize=9,
            color=PALETTE["ink2"],
        )
    ax.axvline(threshold, color=PALETTE["threshold"], ls="--", lw=1)
    ax.text(
        threshold + 0.002,
        1.6,
        f"ship threshold {threshold:+.0%}",
        fontsize=8.5,
        color=PALETTE["ink2"],
        ha="left",
    )
    ax.axvline(0, color=PALETTE["grid"], lw=1)
    ax.set_yticks(
        [0, 1],
        [
            "products with a logged scan\n(the dashboard's population)",
            "pre-registered ITT\n(all routed products)",
        ],
    )
    ax.set_xlim(-0.02, 0.14)
    ax.set_ylim(-0.6, 1.8)
    ax.xaxis.set_major_formatter(lambda v, _: f"{v:+.0%}")
    ax.set_xlabel("relative lift in 7-day yield, 95% interval, complete data")
    ax.set_title("The same experiment, two populations, two conclusions")
    fig.savefig(path)
    plt.close(fig)


def c01_fig4(path: Path) -> None:
    """Reuses abforensics.cli.plot_operating_characteristics from the committed loss sweep."""
    import pandas as pd

    from abforensics.cli import plot_operating_characteristics

    out = ROOT / "results" / "case01"
    meta = json.loads(_need(out / "oc_meta.json").read_text(encoding="utf-8"))
    loss = pd.read_csv(_need(out / "oc_loss_sweep.csv"))
    plot_operating_characteristics(
        loss,
        path,
        int(meta["replicates_scenarios_and_loss_sweep"]),
        float(meta["scenario_lift_reached_scanner"]),
    )


def case01_dark() -> list[Path]:
    fig_dir = C01 / "figures"
    paths = [fig_dir / f"{n}-dark.png" for n in C01_FIGS]
    inp = case01_inputs()
    with dark_style():
        c01_fig1(inp["seg"], paths[0])
        c01_fig2(inp, paths[1])
        c01_fig3(inp, paths[2])
        c01_fig4(paths[3])
    return paths


# --------------------------------------------------------------------------------------------
# Case 02: dark figures
# --------------------------------------------------------------------------------------------

C02_FIGS = [
    "fig1_inviews_by_decile",
    "fig2_one_estimate_four_intervals",
    "fig3_three_estimands",
    "fig4_operating_characteristics",
]
C02_GIF = ["fig5_aa_intervals.gif", "fig5_aa_intervals_still.png"]
C02_BLUE, C02_RED = "#28678a", "#b14d42"


def case02_inputs() -> dict:
    """Notebook cells 1 and 4 to 7 (build_case02_notebook.py), reading the same files."""
    import pandas as pd
    import yaml

    from abforensics.inference.means import difference_in_means
    from abforensics.metrics.ratio import naive_event_rate, ratio_of_sums

    data = _need(ROOT / "data" / "generated" / "case02")
    config = yaml.safe_load((C02 / "config.yaml").read_text(encoding="utf-8"))
    unit = "draw_id"
    users = pd.read_parquet(_need(data / "users.parquet"))
    assignments = pd.read_parquet(_need(data / "assignments.parquet"))
    impressions = pd.read_parquet(_need(data / "impressions.parquet"), columns=[unit])
    clicks = pd.read_parquet(_need(data / "clicks.parquet"), columns=[unit])
    draws = users.merge(assignments, on=unit, validate="one_to_one")
    draws["inviews"] = draws[unit].map(impressions[unit].value_counts()).fillna(0).astype(int)
    draws["clicks"] = draws[unit].map(clicks[unit].value_counts()).fillna(0).astype(int)
    del impressions
    draws["user_rate"] = draws["clicks"] / draws["inviews"]
    assert len(draws) == 115200 and draws["inviews"].min() >= 1, "Case 02 eligible users"
    is_t = draws["arm"].eq("treatment").to_numpy()
    is_c = draws["arm"].eq("control").to_numpy()
    draws["decile"] = pd.qcut(
        draws["pre_period_clicks_21d"].rank(method="first"), 10, labels=range(1, 11)
    ).astype(int)
    rows = []
    for decile in range(1, 11):
        sub = draws[draws["decile"].eq(decile)]
        r = difference_in_means(
            sub.loc[sub["arm"].eq("treatment"), "inviews"].to_numpy(),
            sub.loc[sub["arm"].eq("control"), "inviews"].to_numpy(),
            estimand="in-views per eligible user in activity decile",
            analysis_unit="draw",
        )
        rows.append(
            {
                "decile": decile,
                "gap": r.absolute_difference,
                "lower": r.confidence_interval[0],
                "upper": r.confidence_interval[1],
            }
        )
    deciles = pd.DataFrame(rows)
    naive = naive_event_rate(
        int(draws.loc[is_t, "clicks"].sum()),
        int(draws.loc[is_t, "inviews"].sum()),
        int(draws.loc[is_c, "clicks"].sum()),
        int(draws.loc[is_c, "inviews"].sum()),
    )
    estimand = "platform click-through rate, ratio of expected totals"
    kw = dict(unit_col=unit, arm_col="arm", estimand=estimand)
    delta = ratio_of_sums(draws, "clicks", "inviews", method="delta", **kw)
    jack = ratio_of_sums(draws, "clicks", "inviews", method="jackknife", **kw)
    boot = ratio_of_sums(
        draws,
        "clicks",
        "inviews",
        method="bootstrap",
        resamples=1000,
        seed=config["seed"],
        interval="percentile",
        **kw,
    )
    e1 = difference_in_means(
        draws.loc[is_t, "clicks"].to_numpy(),
        draws.loc[is_c, "clicks"].to_numpy(),
        estimand="clicks per eligible user",
        analysis_unit="draw",
    )
    e3 = difference_in_means(
        draws.loc[is_t, "user_rate"].to_numpy(),
        draws.loc[is_c, "user_rate"].to_numpy(),
        estimand="mean user-level click rate among users with at least one in-view",
        analysis_unit="draw",
    )
    return {
        "deciles": deciles,
        "naive": naive,
        "delta": delta,
        "jack": jack,
        "boot": boot,
        "e1": e1,
        "e3": e3,
        "floor": config["decision_rule"]["ship_if_lower_bound_above_relative"],
    }


def c02_fig1(deciles, path: Path) -> None:
    """build_case02_notebook.py lines 263 to 272 (cell for section 4)."""
    import matplotlib.pyplot as plt

    t = deciles
    plt.figure(figsize=(8, 4))
    plt.errorbar(
        t["decile"],
        t["gap"],
        yerr=np.array([t["gap"] - t["lower"], t["upper"] - t["gap"]]),
        fmt="o",
        color=C02_BLUE,
        capsize=3,
    )
    plt.axhline(0, color="0.5", linewidth=1)
    plt.xlabel("Pre-period activity decile")
    plt.ylabel("In-views per eligible user: treatment minus control")
    plt.title("The denominator falls across activity deciles")
    plt.xticks(range(1, 11))
    plt.savefig(path, dpi=120, bbox_inches="tight")
    plt.close()


def c02_fig2(inp: dict, path: Path) -> None:
    """build_case02_notebook.py lines 308 to 351 (section 5 and 6 cells)."""
    import matplotlib.pyplot as plt

    naive, delta = inp["naive"], inp["delta"]
    wd = delta.relative_confidence_interval[1] - delta.relative_confidence_interval[0]
    wn = naive.relative_confidence_interval[1] - naive.relative_confidence_interval[0]
    width_ratio = wd / wn
    plt.figure(figsize=(8, 4))
    labels = ["Dashboard: impression-level", "User delta", "User jackknife", "User bootstrap"]
    for y, r in enumerate((naive, delta, inp["jack"], inp["boot"])):
        lo, hi = r.relative_confidence_interval
        plt.errorbar(
            r.relative_lift,
            y,
            xerr=np.array([[r.relative_lift - lo], [hi - r.relative_lift]]),
            fmt="o",
            color=C02_RED if y == 0 else C02_BLUE,
            capsize=4,
        )
    plt.yticks(range(4), labels)
    plt.axvline(0, color="0.5", linewidth=1)
    plt.xlabel("Relative lift in platform click-through rate")
    plt.title(f"One E2 estimate; delta interval {width_ratio:.2f} times wider than dashboard")
    plt.savefig(path, dpi=120, bbox_inches="tight")
    plt.close()


def c02_fig3(inp: dict, path: Path) -> None:
    """build_case02_notebook.py lines 387 to 398 (section 7 cell)."""
    import matplotlib.pyplot as plt

    floor = inp["floor"]
    plt.figure(figsize=(8, 4))
    for y, r in enumerate((inp["e1"], inp["delta"], inp["e3"])):
        lo, hi = r.relative_confidence_interval
        plt.errorbar(
            r.relative_lift,
            y,
            xerr=np.array([[r.relative_lift - lo], [hi - r.relative_lift]]),
            fmt="o",
            color=C02_BLUE,
            capsize=4,
        )
    plt.axvline(0, color="0.5", linewidth=1)
    plt.plot([floor, floor], [-0.3, 0.3], color=C02_RED, label="E1 engagement floor")
    plt.yticks(range(3), ["E1: clicks per user", "E2: ratio of totals", "E3: mean user rate"])
    plt.xlabel("Relative lift")
    plt.title("The rates rise; the engagement floor is not cleared")
    plt.legend(loc="upper left")
    plt.savefig(path, dpi=120, bbox_inches="tight")
    plt.close()


def c02_fig4(path: Path) -> None:
    """Reuses plot_case02_sweeps (oc_case02_sweeps.py:405) on the committed sweep tables."""
    import pandas as pd

    from abforensics.simulation.oc_case02_sweeps import plot_case02_sweeps

    out = ROOT / "results" / "case02"
    meta = json.loads(_need(out / "oc_sweep_meta.json").read_text(encoding="utf-8"))
    read = {
        k: pd.read_csv(_need(out / f"oc_sweep_{k}.csv"))
        for k in ("heterogeneity", "tail", "runtime")
    }
    plot_case02_sweeps(
        read["heterogeneity"],
        read["tail"],
        read["runtime"],
        path,
        meta["sweeps_config"]["replicates"],
    )


def case02_dark() -> list[Path]:
    fig_dir = C02 / "figures"
    paths = [fig_dir / f"{n}-dark.png" for n in C02_FIGS]
    with dark_style(inherit=False):  # the light notebook figures never call apply_style()
        inp = case02_inputs()
        c02_fig1(inp["deciles"], paths[0])
        c02_fig2(inp, paths[1])
        c02_fig3(inp, paths[2])
    with dark_style():  # figure 4 comes from plot_case02_sweeps, which calls apply_style()
        c02_fig4(paths[3])
    return paths


# --------------------------------------------------------------------------------------------
# Case 03: dark figures
# --------------------------------------------------------------------------------------------

C03_FIGS = [
    "fig1_one_week_load_assignment",
    "fig2_one_estimate_five_intervals",
    "fig3_exit_switch_on_profiles",
    "fig4_aa_rejection_by_L",
    "fig5_eb_bias_by_washout",
]


def case03_dark() -> list[Path]:
    """Drawing code of scripts/build_case03_notebook.py (cells 'week', 'intervals',
    'aa-figure', 'profile', 'profile-figure', 'washout'), figures only."""
    import matplotlib.pyplot as plt
    import pandas as pd

    from abforensics.inference import time_block as tb
    from abforensics.reporting import PALETTE
    from abforensics.simulation import switchback_load as sl

    results = ROOT / "results" / "case03"
    fig_dir = C03 / "figures"
    paths = {n: fig_dir / f"{n}-dark.png" for n in C03_FIGS}
    with dark_style():
        cfg = sl.SwitchbackConfig()
        L, K, DELTA = cfg.L, cfg.k, cfg.delta  # noqa: N806
        colours = [PALETTE[n] for n in ("control", "treatment", "series3", "ink", "ink2", "muted")]
        run_info = json.loads(_need(results / "run_cell.json").read_text(encoding="utf-8"))
        oc_meta = json.loads(_need(results / "oc_meta.json").read_text(encoding="utf-8"))
        b_oc = int(oc_meta["replicates"])
        draw = pd.read_csv(_need(results / "run_cell.csv"))
        oc_aa = pd.read_csv(_need(results / "oc_aa.csv"))
        oc_effect = pd.read_csv(_need(results / "oc_effect.csv"))
        adjusted = draw["outcome"].eq("adjusted")
        utc, load, h, source = sl.load_series(ROOT, synthetic=False)
        assert source == "opsd" and len(load) == 8760, "the fetched 2019 slice"
        baseline = sl.baseline_hour_of_week(utc, h)
        asg = sl.epoch_assign(len(load), L, np.random.SeedSequence(sl.CASE_SEED))
        layout, a, coins = asg.layout, asg.a, asg.coins
        x = sl.apply_intervention(load, a, delta=DELTA, rho=cfg.rho, k=K)
        y_adj = np.log(x) - baseline
        assert int(coins.sum()) == run_info["treated_epochs"], "committed draw rebuilt"

        # Figure 1
        monday, nxt = pd.Timestamp("2019-01-07", tz="UTC"), pd.Timestamp("2019-01-14", tz="UTC")
        idx = np.flatnonzero((utc >= monday) & (utc < nxt))
        t = utc[idx].tz_convert(None).to_numpy()
        starts = t[layout.epoch_position[idx] == 1]
        fig, axes = plt.subplots(3, 1, figsize=(10, 7.5), sharex=True)
        axes[0].fill_between(t, 0, a[idx], step="post", color=PALETTE["treatment"], alpha=0.5)
        axes[0].step(t, a[idx], where="post", color=PALETTE["ink"], linewidth=1)
        axes[0].set_ylabel("assignment a_t")
        axes[0].set_yticks([0, 1])
        axes[1].plot(t, load[idx], color=PALETTE["muted"], label="load l_t with no incentive (MW)")
        axes[1].plot(t, x[idx], color=PALETTE["ink"], label="load x_t under the assignment (MW)")
        axes[1].set_ylabel("load (MW)")
        axes[1].legend(loc="best")
        axes[2].plot(t, y_adj[idx], color=PALETTE["ink"])
        axes[2].set_ylabel("residual r_t = log x_t - h(t)")
        for ax in axes:
            for s in starts:
                ax.axvline(s, color=PALETTE["grid"], linewidth=0.8, zorder=0)
        axes[0].set_title(
            "One week from 7 January 2019 (UTC): assignment, load and adjusted residual"
        )
        fig.autofmt_xdate()
        fig.savefig(paths[C03_FIGS[0]], dpi=120)
        plt.close(fig)

        # Figure 2
        want = [
            ("E-A", "iid_welch"),
            ("E-B", "jackknife"),
            ("E-C", "one_dependent"),
            ("E-D", "hac_L"),
            ("E-D", "hac_2L"),
            ("E-E-period", "bound"),
        ]
        labels = [
            "E-A iid_welch, w=0",
            "E-B jackknife, w=0",
            "E-C one_dependent, w=0",
            "E-D hac_L, w=0 (main)",
            "E-D hac_2L, w=0 (second interval)",
            "E-E-period bound, w=0\nHorvitz-Thompson, different point estimate",
        ]
        rows = []
        for estimator, method in want:
            one = draw[
                adjusted
                & draw["w"].eq(0)
                & draw["estimator"].eq(estimator)
                & draw["method"].eq(method)
            ]
            assert len(one) == 1 and one["status"].iloc[0] == "ok", f"{estimator} {method}"
            rows.append(one.iloc[0])
        shared = [float(r["estimate"]) for r in rows[:5]]
        fig, ax = plt.subplots(figsize=(9, 4.5))
        for i, r in enumerate(rows):
            y_pos = len(rows) - 1 - i
            lo, hi, est = float(r["lower"]), float(r["upper"]), float(r["estimate"])
            colour = colours[1] if i == 5 else colours[0]
            ax.errorbar(
                est,
                y_pos,
                xerr=[[est - lo], [hi - est]],
                fmt="o" if i != 4 else "D",
                color=colour,
                capsize=4,
                mfc=colour if i != 4 else "none",
            )
        ax.axvline(shared[0], color=PALETTE["muted"], linestyle=":", linewidth=1)
        ax.set_yticks(range(len(rows)))
        ax.set_yticklabels(labels[::-1], fontsize=8)
        ax.set_xlabel("tau_p estimate and 95% interval, log-load scale, adjusted outcome")
        ax.set_title("One estimate, five intervals: committed draw, w = 0")
        fig.savefig(paths[C03_FIGS[1]], dpi=120)
        plt.close(fig)

        # Figure 4 (A/A rejection by L)
        base = (
            oc_aa["series"].eq("opsd_2019")
            & oc_aa["extension"].eq(False)
            & oc_aa["rejection_kind"].eq("type_i")
            & oc_aa["w"].eq(0)
        )
        style = [("o", "-"), ("s", "--"), ("^", "-."), ("v", ":"), ("D", "-"), ("P", "--")]
        fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
        for ax, outcome in zip(axes, ("adjusted", "unadjusted"), strict=True):
            for i, (estimator, method) in enumerate(want):
                part = oc_aa[
                    base
                    & oc_aa["outcome"].eq(outcome)
                    & oc_aa["estimator"].eq(estimator)
                    & oc_aa["method"].eq(method)
                    & oc_aa["k"].eq(0)
                ]
                part = part.sort_values("L")
                assert part["B"].eq(b_oc).all() and len(part) == 6, f"{estimator} {method} rows"
                marker, line = style[i]
                ax.errorbar(
                    part["L"],
                    part["rejection"],
                    yerr=part["rejection_mc_se"],
                    color=colours[i],
                    marker=marker,
                    linestyle=line,
                    capsize=3,
                    label=f"{estimator} {method}",
                )
            ax.axhline(0.05, color=PALETTE["threshold"], linestyle="--", linewidth=1)
            ax.set_xscale("log", base=2)
            ax.set_xticks([1, 2, 4, 6, 12, 24])
            ax.set_xticklabels([1, 2, 4, 6, 12, 24])
            ax.set_xlabel("epoch length L (hours)")
            ax.set_title(f"A/A rejection, {outcome} outcome, k = 0, w = 0")
        axes[0].set_ylabel("rejection of a true null (bars: 1 MC SE; dashed: 5%)")
        axes[1].legend(loc="upper left", fontsize=8)
        fig.savefig(paths[C03_FIGS[3]], dpi=120)
        plt.close(fig)

        # Figure 3 (exit and switch-on profiles)
        n_off = min(2 * K, L)
        first = np.flatnonzero(layout.epoch_position == 1)[1:]
        off = np.arange(n_off)
        assert (layout.epoch_position[first[:, None] + off] == off + 1).all(), "window in epoch"
        resid = y_adj[first[:, None] + off]
        prev, now = coins[:-1], coins[1:]
        groups = {"T>C": prev & ~now, "C>C": ~prev & ~now, "C>T": ~prev & now, "T>T": prev & now}
        pairs = {"exit": ("T>C", "C>C"), "switch_on": ("C>T", "T>T")}
        out = []
        for name, (g1, g0) in pairs.items():
            r1, r0 = resid[groups[g1]], resid[groups[g0]]
            diff = r1.mean(axis=0) - r0.mean(axis=0)
            se = np.sqrt(r1.var(axis=0, ddof=1) / len(r1) + r0.var(axis=0, ddof=1) / len(r0))
            for j in range(n_off):
                out.append(
                    {
                        "profile": name,
                        "offset": j + 1,
                        "estimate": diff[j],
                        "lower": diff[j] - tb.Z95 * se[j],
                        "upper": diff[j] + tb.Z95 * se[j],
                    }
                )
        profile = pd.DataFrame(out)
        fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
        titles = {
            "exit": "Exit: treated-to-control minus control-to-control",
            "switch_on": "Switch-on: control-to-treated minus treated-to-treated",
        }
        for ax, name in zip(axes, pairs, strict=True):
            part = profile[profile["profile"].eq(name)]
            ax.errorbar(
                part["offset"],
                part["estimate"],
                capsize=3,
                marker="o",
                color=colours[0],
                yerr=[part["estimate"] - part["lower"], part["upper"] - part["estimate"]],
            )
            ax.axhline(0, color=PALETTE["muted"], linewidth=1)
            ax.axvline(
                K + 0.5, color=PALETTE["threshold"], linestyle=":", label=f"carryover order k = {K}"
            )
            ax.set_xlabel("epoch position after the switch (hours)")
            ax.set_title(titles[name], fontsize=10)
        axes[0].set_ylabel("difference in mean residual r_t (adjusted)")
        axes[0].legend(loc="best")
        fig.suptitle("Descriptive epoch-level intervals, committed draw", fontsize=9)
        fig.savefig(paths[C03_FIGS[2]], dpi=120)
        plt.close(fig)

        # Figure 5 (E-B bias by washout)
        sel = (
            oc_effect["series"].eq("opsd_2019")
            & oc_effect["L"].eq(L)
            & oc_effect["k"].eq(K)
            & oc_effect["delta"].eq(DELTA)
            & oc_effect["estimator"].eq("E-B")
            & oc_effect["method"].eq("jackknife")
        )
        fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
        for ax, outcome in zip(axes, ("adjusted", "unadjusted"), strict=True):
            for i, rho in enumerate((0.0, 0.5, 1.0)):
                part = oc_effect[sel & oc_effect["outcome"].eq(outcome) & oc_effect["rho"].eq(rho)]
                part = part.sort_values("w")
                assert part["B"].eq(b_oc).all() and len(part) == 4, f"E-B rows at rho {rho}"
                ax.errorbar(
                    part["w"],
                    part["bias"],
                    yerr=part["bias_mc_se"],
                    color=colours[i],
                    marker="o",
                    capsize=3,
                    label=f"rho = {rho:g}",
                )
            ax.axhline(0, color=PALETTE["muted"], linewidth=1)
            ax.set_xticks([0, 1, 2, 4])
            ax.set_xlabel("washout w (hours)")
            ax.set_title(f"{outcome} outcome")
        axes[0].set_ylabel("bias against E-B's own truth (bars: 1 MC SE)")
        axes[0].legend(loc="best")
        fig.suptitle("E-B jackknife bias against washout: L = 6, k = 4, delta = 2%", fontsize=11)
        fig.savefig(paths[C03_FIGS[4]], dpi=120)
        plt.close(fig)
    return [paths[n] for n in C03_FIGS]


# --------------------------------------------------------------------------------------------
# Animations
# --------------------------------------------------------------------------------------------


def render_interval_frames(panels, n, title, reference_lines, xlabel, count_text) -> list:
    """One RGB frame per replicate: intervals 1..k in each panel, newest at the bottom.

    ``panels`` is a list of dicts with ``title``, ``lo``, ``hi``, ``est`` (length-n arrays) and
    ``colour`` (list of n colours). ``reference_lines`` are (x, linestyle, label) triples.
    ``count_text(panel_index, k)`` gives the running count shown in each panel.
    """
    import matplotlib as mpl
    import matplotlib.pyplot as plt

    from abforensics.reporting import apply_style

    frames = []
    with mpl.rc_context():
        apply_style()
        mpl.rcParams.update({"figure.facecolor": "white", "axes.facecolor": "white"})
        fig = plt.figure(figsize=(CANVAS[0] / 200, CANVAS[1] / 200), dpi=200, layout="constrained")
        axes = fig.subplots(1, len(panels), sharex=True, sharey=True)
        lo_all = min(float(np.min(p["lo"])) for p in panels)
        hi_all = max(float(np.max(p["hi"])) for p in panels)
        pad = 0.05 * (hi_all - lo_all)
        for ax, p in zip(axes, panels, strict=True):
            for x, style, _ in reference_lines:
                ax.axvline(x, color="#52514e", linestyle=style, linewidth=1.2)
            ax.set_xlim(lo_all - pad, hi_all + pad)
            ax.set_ylim(n + 1, 0)
            ax.set_title(p["title"], fontsize=10)
            ax.set_xlabel(xlabel)
            ax.xaxis.set_major_formatter(lambda v, _: f"{v:+.1%}")
            ax.tick_params(labelsize=8)
        axes[0].set_ylabel("replicate")
        handles = [
            plt.Line2D([], [], color="#52514e", linestyle=s, label=lab)
            for _, s, lab in reference_lines
        ]
        fig.legend(handles=handles, loc="outside lower center", ncol=len(handles), fontsize=8)
        head = fig.suptitle("", x=0.01, ha="left", fontsize=11, fontweight="bold")
        for k in range(1, n + 1):
            for ax, p in zip(axes, panels, strict=True):
                j = k - 1
                ax.hlines(k, p["lo"][j], p["hi"][j], color=p["colour"][j], linewidth=1.6)
                ax.plot(p["est"][j], k, "o", color=p["colour"][j], markersize=3)
            for i, (ax, p) in enumerate(zip(axes, panels, strict=True)):
                extra = count_text(i, k)
                ax.set_title(p["title"] + (f"\n{extra}" if extra else ""), fontsize=10)
            head.set_text(f"{title}: replicate {k} of {n}")
            fig.canvas.draw()
            frame = np.asarray(fig.canvas.buffer_rgba())[:, :, :3].copy()
            assert frame.shape == (CANVAS[1], CANVAS[0], 3), f"canvas {frame.shape}"
            frames.append(frame)
        plt.close(fig)
    return frames


def case01_gif() -> list[Path]:
    import yaml

    from abforensics.simulation.operating_characteristics import (
        scenario_config,
        scenario_variants,
        simulate_replicates,
    )

    config = yaml.safe_load((C01 / "config.yaml").read_text(encoding="utf-8"))
    lift = float(
        config["operating_characteristics"].get("scenario_lift", config["true_relative_lift"])
    )
    ((_, variants),) = scenario_variants(config, ("D",))
    reps = simulate_replicates(
        scenario_config(config, lift=lift), variants, MAX_FRAMES, SEED_CASE01_GIF
    )
    floor = float(config["decision_rule"]["ship_if_lower_bound_above_relative"])
    true_itt = float(reps["true_effect_itt"].mean())
    assert f"{true_itt:+.2%}" == "+2.55%", f"true ITT lift {true_itt:+.4%}"

    def part(estimator, title, colour):
        g = reps[reps["estimator"] == estimator].sort_values("replicate")
        assert len(g) == MAX_FRAMES
        return {
            "title": title,
            "lo": g["ci_low"].to_numpy(),
            "hi": g["ci_high"].to_numpy(),
            "est": g["estimate"].to_numpy(),
            "colour": [colour] * len(g),
        }

    from abforensics.reporting import PALETTE

    panels = [
        part("dashboard_day14", "Dashboard reading, day 14", PALETTE["treatment"]),
        part("itt_routed", "Pre-registered ITT", PALETTE["control"]),
    ]
    frames = render_interval_frames(
        panels,
        MAX_FRAMES,
        "Scenario D, 95% intervals of the relative lift",
        [(true_itt, "-", f"true ITT lift {true_itt:+.2%}"), (floor, "--", f"{floor:+.1%} floor")],
        "relative lift",
        lambda i, k: "",
    )
    fig_dir = C01 / "figures"
    write_gif(frames, fig_dir / C01_GIF[0])
    write_still(frames[-1], fig_dir / C01_GIF[1])
    return [fig_dir / n for n in C01_GIF]


def case02_gif() -> list[Path]:
    import pandas as pd

    from abforensics.metrics.ratio import naive_event_rate, ratio_of_sums_arrays
    from abforensics.reporting import PALETTE

    raw = _need(ROOT / "data" / "raw" / "ebnerd_small" / "train" / "behaviors.parquet")
    beh = pd.read_parquet(raw, columns=["user_id", "article_ids_inview", "article_ids_clicked"])
    per_user = pd.DataFrame(
        {
            "m": beh["article_ids_inview"].map(len).groupby(beh["user_id"]).sum(),
            "c": beh["article_ids_clicked"].map(len).groupby(beh["user_id"]).sum(),
        }
    )
    c, m = per_user["c"].to_numpy(float), per_user["m"].to_numpy(float)
    rng = np.random.default_rng(SEED_CASE02_GIF)
    naive_r, user_r = [], []
    for _ in range(MAX_FRAMES):
        arm = rng.random(len(c)) < 0.5
        naive_r.append(
            naive_event_rate(
                int(c[arm].sum()), int(m[arm].sum()), int(c[~arm].sum()), int(m[~arm].sum())
            )
        )
        user_r.append(
            ratio_of_sums_arrays(
                c[arm],
                m[arm],
                c[~arm],
                m[~arm],
                method="delta",
                estimand="platform click-through rate, A/A split",
            )
        )

    def part(results, title):
        lo = np.array([r.relative_confidence_interval[0] for r in results])
        hi = np.array([r.relative_confidence_interval[1] for r in results])
        miss = (lo > 0) | (hi < 0)
        colour = [PALETTE["treatment"] if x else PALETTE["control"] for x in miss]
        return {
            "title": title,
            "lo": lo,
            "hi": hi,
            "miss": miss,
            "colour": colour,
            "est": np.array([r.relative_lift for r in results]),
        }

    panels = [
        part(naive_r, "Impression-level (dashboard) interval"),
        part(user_r, "User-level delta-method interval"),
    ]

    def count_text(i, k):
        return f"intervals missing zero: {int(panels[i]['miss'][:k].sum())} of {k}"

    frames = render_interval_frames(
        panels,
        MAX_FRAMES,
        "A/A splits, 95% intervals of the relative CTR difference",
        [(0.0, "-", "zero (no true difference)")],
        "relative CTR difference",
        count_text,
    )
    fig_dir = C02 / "figures"
    write_gif(frames, fig_dir / C02_GIF[0])
    write_still(frames[-1], fig_dir / C02_GIF[1])
    return [fig_dir / n for n in C02_GIF]


# --------------------------------------------------------------------------------------------
# Command line
# --------------------------------------------------------------------------------------------


def targets(case: str, only: str | None) -> list[Path]:
    """Every path a case would write for the chosen kind."""
    spec = {
        "01": (C01, [f"{n}-dark.png" for n in C01_FIGS], C01_GIF),
        "02": (C02, [f"{n}-dark.png" for n in C02_FIGS], C02_GIF),
        "03": (C03, [f"{n}-dark.png" for n in C03_FIGS], []),
    }[case]
    root, dark, gif = spec
    names = (dark if only in (None, "dark") else []) + (gif if only in (None, "gif") else [])
    return [root / "figures" / n for n in names]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--case", required=True, choices=["01", "02", "03", "all"])
    ap.add_argument("--only", choices=["dark", "gif"], help="build only dark PNGs or only GIFs")
    args = ap.parse_args(argv)
    cases = ["01", "02", "03"] if args.case == "all" else [args.case]
    runners = {
        ("01", "dark"): case01_dark,
        ("01", "gif"): case01_gif,
        ("02", "dark"): case02_dark,
        ("02", "gif"): case02_gif,
        ("03", "dark"): case03_dark,
    }
    status = 0
    for case in cases:
        for kind in ("dark", "gif"):
            if args.only not in (None, kind) or (case, kind) not in runners:
                continue
            want = targets(case, kind)
            present = [p for p in want if p.exists()]
            if present:
                print(f"case {case} {kind}: STOP, exists: {[p.name for p in present]}")
                status = 1
                continue
            try:
                written = runners[(case, kind)]()
            except MissingInput as exc:
                print(f"case {case} {kind}: STOP, {exc}")
                status = 1
                continue
            for p in written:
                print(f"case {case} {kind}: wrote {p.relative_to(ROOT).as_posix()}")
    return status


if __name__ == "__main__":
    sys.exit(main())
