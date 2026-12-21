"""Build the Case 03 notebook from the eight steps of the diagnostic workflow.

The notebook defines no estimator and no function. It rebuilds the committed draw with package
functions, reads `results/case03/run_cell.csv` for the estimates and the record tables for the
operating characteristics, and computes one descriptive event-study profile in a cell tagged
`profile`, which has no package function.
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import nbformat as nbf

OUT = (
    Path(__file__).resolve().parents[1]
    / "case_studies"
    / "03_when_time_becomes_the_unit"
    / "analysis.ipynb"
)
cells: list = []


def md(text: str, cid: str) -> None:
    cells.append(nbf.v4.new_markdown_cell(text.strip("\n"), id=cid))


def code(text: str, cid: str, tags: list[str] | None = None) -> None:
    cell = nbf.v4.new_code_cell(text.strip("\n"), id=cid)
    if tags:
        cell.metadata["tags"] = tags
    cells.append(cell)


md(
    """
# Case 03: When time becomes the treatment unit

**Decision owner, in the simulated scenario:** the grid operator's programme lead. The action
space is ship, hold or continue a demand-shifting incentive that lowers load in the hours it is
active. The rule reads one parameter, the sustained-policy effect tau_p, from E-B at washout
w = k with the delete-one-epoch jackknife and a two-sided 95% normal interval. The floor
F = log(1 - 0.005) is a proposed threshold.

| Order | Condition | Action |
|---|---|---|
| 1 | Upper bound on tau_p at or below F | Ship |
| 2 | Lower bound on tau_p above F | Hold |
| 3 | Otherwise | Continue |

**Disclosure.** The load is real: German hourly load for 2019 from Open Power System Data,
version 2020-10-06, column `DE_load_actual_entsoe_transparency`. The incentive, its effect and
its rebound are simulated, and no operator ran this experiment.

| Unit | Definition |
|---|---|
| Randomisation unit | The epoch: a run of consecutive hours that share one fair coin flip |
| Exposure unit | The hour, with the assignments of the k hours before it |
| Outcome-observation unit | The hour: y_t is the log of hourly load in MW |
| Analysis unit | Declared per estimator; the dashboard's is the hour |

Each estimator is reported on the baseline-adjusted outcome r_t = y_t - h(t), where h is the
hour-of-week mean of log load fitted on the 2018 slice, and on the unadjusted log load; the
adjusted outcome is the primary one. Every number below is labelled with its
estimator, method, outcome, L, k, w, delta, rho and the truth it is scored against. The
committed draw is one cell: L = 6, k = 4, delta = 2%, rho = 0.5, on the case seed. Rates and
biases come from the committed operating-characteristic tables, each with its flag columns.
""",
    "intro",
)

code(
    """
import json
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

from abforensics.inference import time_block as tb
from abforensics.reporting import PALETTE, apply_style
from abforensics.simulation import switchback_load as sl

apply_style()
ROOT = Path.cwd()
while not (ROOT / "pyproject.toml").exists():
    ROOT = ROOT.parent
CASE = ROOT / "case_studies" / "03_when_time_becomes_the_unit"
FIG = CASE / "figures"
FIG.mkdir(exist_ok=True)
RESULTS = ROOT / "results" / "case03"
cfg = sl.SwitchbackConfig()
L, K, DELTA, RHO = cfg.L, cfg.k, cfg.delta, cfg.rho
TAG = f"[L={L} k={K} delta={DELTA:g} rho={RHO:g}]"
COLOURS = [PALETTE[n] for n in ("control", "treatment", "series3", "ink", "ink2", "muted")]
FLAGS = ["flag_bias", "flag_coverage", "flag_rejection"]
SHOW = ["outcome", "estimator", "method", "w", "estimand", "truth", "estimate", "lower",
        "upper", "covers", "reject", "p_value", "status", "n_qualifying_first",
        "n_qualifying_second"]
run_info = json.loads((RESULTS / "run_cell.json").read_text(encoding="utf-8"))
assert run_info["source"] == "opsd", "run_cell.csv comes from the fetched 2019 slice"
assert run_info["case_seed"] == sl.CASE_SEED, "the committed draw is the case seed's draw"
oc_meta = json.loads((RESULTS / "oc_meta.json").read_text(encoding="utf-8"))
assert "replicates" in oc_meta, "oc_meta.json carries the replicate count under 'replicates'"
B_OC = int(oc_meta["replicates"])
draw_code, record_code = run_info["code_sha256"][:12], oc_meta["code_sha256"][:12]
same_code = draw_code == record_code
print(f"{TAG} replicate count B = {B_OC}, read from oc_meta.json key 'replicates'")
print(f"{TAG} draw code {draw_code}, record code {record_code}; "
      f"draw code equals record code: {same_code}")
print(f"ABF_VALUE provenance source={run_info['source']} case_seed={run_info['case_seed']} "
      f"draw_code={draw_code} record_code={record_code} "
      f"draw_code_equals_record_code={same_code}")
draw = pd.read_csv(RESULTS / "run_cell.csv")
oc_aa =pd.read_csv(RESULTS / "oc_aa.csv")
oc_effect = pd.read_csv(RESULTS / "oc_effect.csv")
adjusted = draw["outcome"].eq("adjusted")
print(f"{TAG} run_cell.csv rows: {len(draw)}; source: {run_info['source']}")
print(f"{TAG} operating-characteristic rows read: oc_aa {len(oc_aa)}, oc_effect {len(oc_effect)}")
""",
    "setup",
)

md(
    """
## 1. The design and the realised coin flips

The design is stated before any effect is read. Each epoch has one fair coin. The first and the
last epoch are 2L hours long and every other epoch is L hours long, so the cost is two fewer
epochs than uniform L-hour epochs. The committed draw is the case seed's draw, made once. The
check compares the realised treated share of epochs with one half by an exact two-sided
binomial test and flags below p = 0.001; the wording is "flagged" or "did not flag".
""",
    "design-md",
)

code(
    """
utc, load, h, source = sl.load_series(ROOT, synthetic=False)
assert source == "opsd" and len(load) == 8760, "the fetched 2019 slice, 8,760 hours"
baseline = sl.baseline_hour_of_week(utc, h)
asg = sl.epoch_assign(len(load), L, np.random.SeedSequence(sl.CASE_SEED))
layout, a, coins = asg.layout, asg.a, asg.coins
x = sl.apply_intervention(load, a, delta=DELTA, rho=RHO, k=K)
y_adj, y_raw = np.log(x) - baseline, np.log(x)
for w in cfg.washouts:
    r = tb.epoch_difference(y_adj, a, layout.epoch_id, layout.epoch_position, washout=w)
    pick = (adjusted & draw["estimator"].eq("E-B") & draw["method"].eq("jackknife")
            & draw["w"].eq(w))
    row = draw[pick].iloc[0]
    assert abs(r.estimate - row["estimate"]) < 1e-9, f"E-B w={w} estimate against the csv"
    assert abs(r.upper - row["upper"]) < 1e-9, f"E-B w={w} upper bound against the csv"
treated, n_ep = int(coins.sum()), int(layout.n_epochs)
assert treated == run_info["treated_epochs"] and n_ep == run_info["n_epochs"], "draw rebuilt"
lengths = pd.Series(np.bincount(layout.epoch_id)).value_counts().sort_index()
print(f"{TAG} epochs: {n_ep}; epoch lengths in hours, length: count = {lengths.to_dict()}")
print(f"{TAG} first randomisation points, 1-based hour numbers: {layout.points[:4].tolist()}")
print(f"{TAG} coin: default_rng(SeedSequence({sl.CASE_SEED})).random(epochs) < 0.5, case seed")
p_binom = float(stats.binomtest(treated, n_ep, 0.5).pvalue)
flagged = p_binom < 0.001
verdict = "flagged" if flagged else "did not flag"
print(f"{TAG} treated epochs {treated} of {n_ep}, share {treated / n_ep:.4f}")
print(f"{TAG} exact two-sided binomial p = {p_binom:.4g} against one half; the check {verdict}")
print(f"ABF_VALUE treated_share treated={treated} epochs={n_ep} share={treated / n_ep!r} "
      f"p={p_binom!r} flagged={flagged}")
""",
    "design",
)

md(
    """
## 2. One week: assignment, load and the baseline-adjusted residual

Figure 1 shows seven calendar days from Monday 7 January 2019 (UTC), fixed by the calendar and
not by what the week shows. The top panel is the assignment, the middle panel the load before
and after the simulated incentive, the bottom panel the residual r_t. The residual SD of the
whole 2019 series, adjusted and unadjusted, is printed beside the figure.
""",
    "week-md",
)

code(
    """
monday, next_monday = pd.Timestamp("2019-01-07", tz="UTC"), pd.Timestamp("2019-01-14", tz="UTC")
idx = np.flatnonzero((utc >= monday) & (utc < next_monday))
assert len(idx) == 168, "one calendar week of hourly stamps"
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
axes[0].set_title("One week from 7 January 2019 (UTC): assignment, load and adjusted residual")
fig.autofmt_xdate()
fig.savefig(FIG / "fig1_one_week_load_assignment.png", dpi=120)
plt.close(fig)
assert (FIG / "fig1_one_week_load_assignment.png").stat().st_size > 0, "figure 1 non-empty"
n_week = int(a[idx].sum())
print(f"{TAG} figure 1: 168 hours from 2019-01-07 UTC, {n_week} of them in treated epochs")
sd_adj = float(np.std(np.log(load) - baseline, ddof=1))
sd_raw = float(np.std(np.log(load), ddof=1))
print(f"{TAG} residual SD of the 2019 load with no incentive, adjusted outcome "
      f"log l_t - h(t), ddof 1: {sd_adj:.6f}")
print(f"{TAG} residual SD of the 2019 load with no incentive, unadjusted outcome "
      f"log l_t, ddof 1: {sd_raw:.6f}")
print(f"ABF_VALUE residual_sd adjusted={sd_adj!r} unadjusted={sd_raw!r}")
""",
    "week",
)

md(
    """
## 3. The dashboard's analysis: E-A

E-A is the hour-level difference in means over all hours with an IID Welch interval. It is the
analysis the dashboard ran, and it is labelled invalid for tau_p because hours inside an epoch
share one coin flip. Its estimate and interval are recorded here as the dashboard read them.
""",
    "dashboard-md",
)

code(
    """
pick = (adjusted & draw["w"].eq(0) & draw["estimator"].eq("E-A")
        & draw["method"].eq("iid_welch"))
ea = draw[pick].iloc[0]
print(f"{TAG} E-A iid_welch, adjusted, w=0, estimand tau_p (hours k+1 to T), "
      f"own truth {ea['truth']:.6f}:")
print(f"{TAG} estimate {ea['estimate']:.6f}, 95% interval ({ea['lower']:.6f}, "
      f"{ea['upper']:.6f}), status {ea['status']}")
print("ABF_VALUE E-A iid_welch adjusted w=0 "
      f"estimate={float(ea['estimate'])!r} lower={float(ea['lower'])!r} "
      f"upper={float(ea['upper'])!r}")
""",
    "dashboard",
)

md(
    """
## 4. Re-analyse at the epoch: E-B at w = 0

E-B is the difference of hour-weighted means over retained hours with the delete-one-epoch
jackknife of the ratio of epoch sums, so the epoch is the unit. At w = 0 its point estimate
equals E-A's, E-C's and E-D's: one estimate with different intervals. Figure 2 draws the
intervals of the four hour-level and epoch-level variance forms on that shared estimate, and
the design-based interval of E-E-period beside them as a different point estimate. Figure 4
reads the committed A/A rows at k = 0: rejection of a true null per epoch length L.
""",
    "intervals-md",
)

code(
    """
WANT = [("E-A", "iid_welch"), ("E-B", "jackknife"), ("E-C", "one_dependent"),
        ("E-D", "hac_L"), ("E-D", "hac_2L"), ("E-E-period", "bound")]
LABELS = ["E-A iid_welch, w=0", "E-B jackknife, w=0", "E-C one_dependent, w=0",
          "E-D hac_L, w=0 (main)", "E-D hac_2L, w=0 (second interval)",
          "E-E-period bound, w=0\\nHorvitz-Thompson, different point estimate"]
rows = []
for estimator, method in WANT:
    one = draw[adjusted & draw["w"].eq(0) & draw["estimator"].eq(estimator)
               & draw["method"].eq(method)]
    assert len(one) == 1, f"one run_cell row for {estimator} {method}"
    assert one["status"].iloc[0] == "ok", f"{estimator} {method} status is ok"
    rows.append(one.iloc[0])
shared = [float(r["estimate"]) for r in rows[:5]]
assert max(shared) - min(shared) < 1e-9, "E-A = E-B = E-C = E-D estimate to 1e-9"
print(f"{TAG} shared point estimate of E-A, E-B, E-C, E-D, adjusted, w=0, estimand tau_p: "
      f"{shared[0]:.6f}")
table = pd.DataFrame([r[SHOW] for r in rows]).rename(columns={"truth": "own_truth"})
table["width"] = table["upper"] - table["lower"]
table["width_vs_E-A"] = table["width"] / table["width"].iloc[0]
print(table.assign(L=L, k=K, delta=DELTA, rho=RHO).to_string(index=False))
eb0 = draw[adjusted & draw["w"].eq(0) & draw["estimator"].eq("E-B")
           & draw["method"].eq("jackknife")].iloc[0]
print("ABF_VALUE E-B jackknife adjusted w=0 "
      f"estimate={float(eb0['estimate'])!r} lower={float(eb0['lower'])!r} "
      f"upper={float(eb0['upper'])!r}")
fig, ax = plt.subplots(figsize=(9, 4.5))
for i, r in enumerate(rows):
    y_pos = len(rows) - 1 - i
    lo, hi, est = float(r["lower"]), float(r["upper"]), float(r["estimate"])
    colour = COLOURS[1] if i == 5 else COLOURS[0]
    ax.errorbar(est, y_pos, xerr=[[est - lo], [hi - est]], fmt="o" if i != 4 else "D",
                color=colour, capsize=4, mfc=colour if i != 4 else "none")
ax.axvline(shared[0], color=PALETTE["muted"], linestyle=":", linewidth=1)
ax.set_yticks(range(len(rows)))
ax.set_yticklabels(LABELS[::-1], fontsize=8)
ax.set_xlabel("tau_p estimate and 95% interval, log-load scale, adjusted outcome")
ax.set_title("One estimate, five intervals: committed draw, w = 0")
fig.savefig(FIG / "fig2_one_estimate_five_intervals.png", dpi=120)
plt.close(fig)
assert (FIG / "fig2_one_estimate_five_intervals.png").stat().st_size > 0, "figure 2 non-empty"
""",
    "intervals",
)

code(
    """
base = (oc_aa["series"].eq("opsd_2019") & oc_aa["extension"].eq(False)
        & oc_aa["rejection_kind"].eq("type_i") & oc_aa["w"].eq(0))
STYLE = [("o", "-"), ("s", "--"), ("^", "-."), ("v", ":"), ("D", "-"), ("P", "--")]
used = []
fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
for ax, outcome in zip(axes, ("adjusted", "unadjusted"), strict=True):
    for i, (estimator, method) in enumerate(WANT):
        part = oc_aa[base & oc_aa["outcome"].eq(outcome) & oc_aa["estimator"].eq(estimator)
                     & oc_aa["method"].eq(method) & oc_aa["k"].eq(0)]
        part = part.sort_values("L")
        assert part["B"].eq(B_OC).all() and len(part) == 6, f"{estimator} {method} rows"
        used.append(part)
        marker, line = STYLE[i]
        ax.errorbar(part["L"], part["rejection"], yerr=part["rejection_mc_se"],
                    color=COLOURS[i], marker=marker, linestyle=line, capsize=3,
                    label=f"{estimator} {method}")
    ax.axhline(0.05, color=PALETTE["threshold"], linestyle="--", linewidth=1)
    ax.set_xscale("log", base=2)
    ax.set_xticks([1, 2, 4, 6, 12, 24])
    ax.set_xticklabels([1, 2, 4, 6, 12, 24])
    ax.set_xlabel("epoch length L (hours)")
    ax.set_title(f"A/A rejection, {outcome} outcome, k = 0, w = 0")
axes[0].set_ylabel("rejection of a true null (bars: 1 MC SE; dashed: 5%)")
axes[1].legend(loc="upper left", fontsize=8)
fig.savefig(FIG / "fig4_aa_rejection_by_L.png", dpi=120)
plt.close(fig)
assert (FIG / "fig4_aa_rejection_by_L.png").stat().st_size > 0, "figure 4 non-empty"
cols = ["series", "L", "k", "w", "outcome", "estimator", "method", "B", "rejection",
        "rejection_mc_se", *FLAGS]
print("Figure 4 rows used (oc_aa.csv, series opsd_2019, extension False, rejection_kind type_i,")
print("w = 0, k = 0):")
print(pd.concat(used)[cols].to_string(index=False))
""",
    "aa-figure",
)

md(
    """
## 5. The trace: exit and switch-on profiles

A treated hour leaves a trace, so the hours after a switch differ from the same epoch
positions after no switch. The next cell computes the event-study profile on the committed
draw. It is a descriptive profile and not a validated estimator: it takes one residual per
epoch and offset, subtracts the group means of the no-switch epochs and attaches a normal
interval from the epoch values. Neighbouring transition groups use the same epoch's coin, so
the intervals are descriptive only. The table and the figure show per-offset 95% intervals. The
verdict on the exit profile reads simultaneous intervals over the K = 4 offsets within the
carryover order, at the Bonferroni critical value. The window stops at the next randomisation
point, which is why offsets run to min(2k, L).
""",
    "profile-md",
)

code(
    """
# descriptive profile, not a validated estimator
n_off = min(2 * K, L)
first = np.flatnonzero(layout.epoch_position == 1)[1:]
off = np.arange(n_off)
assert (layout.epoch_position[first[:, None] + off] == off + 1).all(), "window inside the epoch"
resid = y_adj[first[:, None] + off]
prev, now = coins[:-1], coins[1:]
GROUPS = {"T>C": prev & ~now, "C>C": ~prev & ~now, "C>T": ~prev & now, "T>T": prev & now}
PAIRS = {"exit": ("T>C", "C>C"), "switch_on": ("C>T", "T>T")}
crit = float(stats.norm.ppf(1 - 0.05 / (2 * K)))
print(f"{TAG} Bonferroni critical value over K = {K} offsets: {crit:.6f} (per-offset: {tb.Z95})")
out = []
for name, (g1, g0) in PAIRS.items():
    r1, r0 = resid[GROUPS[g1]], resid[GROUPS[g0]]
    diff = r1.mean(axis=0) - r0.mean(axis=0)
    se = np.sqrt(r1.var(axis=0, ddof=1) / len(r1) + r0.var(axis=0, ddof=1) / len(r0))
    for j in range(n_off):
        out.append({"profile": name, "offset": j + 1, "epochs_first": len(r1),
                    "epochs_second": len(r0), "estimate": diff[j],
                    "lower": diff[j] - tb.Z95 * se[j], "upper": diff[j] + tb.Z95 * se[j],
                    "lower_simul": diff[j] - crit * se[j], "upper_simul": diff[j] + crit * se[j]})
profile = pd.DataFrame(out)
profile["excludes_zero"] = (profile["lower"] > 0) | (profile["upper"] < 0)
profile["excludes_zero_simul"] = (profile["lower_simul"] > 0) | (profile["upper_simul"] < 0)
print(f"{TAG} adjusted outcome, offsets 1 to {n_off} hours after the switch; epochs by group:")
print({g: int(m.sum()) for g, m in GROUPS.items()})
print("exit = T>C minus C>C (treated to control against control to control);")
print("switch_on = C>T minus T>T (control to treated against treated to treated).")
print(profile.assign(L=L, k=K, delta=DELTA, rho=RHO, outcome="adjusted").to_string(index=False))
exit_in = profile["profile"].eq("exit") & profile["offset"].le(K)
exit_differs = bool(profile.loc[exit_in, "excludes_zero_simul"].any())
n_excl = int(profile.loc[exit_in, "excludes_zero_simul"].sum())
n_unadj = int(profile.loc[exit_in, "excludes_zero"].sum())
word = "differs from zero" if exit_differs else "does not differ from zero"
print(f"{TAG} exit profile {word}: {n_excl} of {K} simultaneous (Bonferroni) intervals at "
      f"offsets 1 to {K} exclude zero")
print(f"{TAG} for information, unadjusted 95% intervals excluding zero: {n_unadj} of {K}")
for _, r in profile[profile["profile"].eq("exit")].iterrows():
    print(f"ABF_VALUE exit_profile offset={int(r['offset'])} estimate={r['estimate']!r} "
          f"lower={r['lower']!r} upper={r['upper']!r} lower_simul={r['lower_simul']!r} "
          f"upper_simul={r['upper_simul']!r}")
print(f"ABF_VALUE exit_profile_differs differs={exit_differs} method=bonferroni "
      f"critical_value={crit!r} simultaneous_intervals_excluding_zero={n_excl} of={K} "
      f"unadjusted_95_intervals_excluding_zero={n_unadj}")
""",
    "profile",
    tags=["profile"],
)

code(
    """
fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
TITLES = {"exit": "Exit: treated-to-control minus control-to-control",
          "switch_on": "Switch-on: control-to-treated minus treated-to-treated"}
for ax, name in zip(axes, PAIRS, strict=True):
    part = profile[profile["profile"].eq(name)]
    ax.errorbar(part["offset"], part["estimate"], capsize=3, marker="o", color=COLOURS[0],
                yerr=[part["estimate"] - part["lower"], part["upper"] - part["estimate"]])
    ax.axhline(0, color=PALETTE["muted"], linewidth=1)
    ax.axvline(K + 0.5, color=PALETTE["threshold"], linestyle=":", label=f"carryover order k = {K}")
    ax.set_xlabel("epoch position after the switch (hours)")
    ax.set_title(TITLES[name], fontsize=10)
axes[0].set_ylabel("difference in mean residual r_t (adjusted)")
axes[0].legend(loc="best")
fig.suptitle("Descriptive epoch-level intervals, committed draw", fontsize=9)
fig.savefig(FIG / "fig3_exit_switch_on_profiles.png", dpi=120)
plt.close(fig)
assert (FIG / "fig3_exit_switch_on_profiles.png").stat().st_size > 0, "figure 3 non-empty"
""",
    "profile-figure",
)

md(
    """
## 6. The three estimands: E-G, E-H and E-E

tau_0 is the switch-on effect, tau_1 the exit rebound and tau_p the sustained-policy effect.
E-G targets tau_0, E-H targets tau_1, and E-E (Horvitz-Thompson, design-based) targets tau_p
at hour and period resolution. Each row is scored only against its own truth, printed beside
the estimate. The interval of E-E-hour is empty here because its variance bound is stated only
where L = k. The JOINT rows carry the Bonferroni rectangle for (tau_0, tau_1).
""",
    "estimands-md",
)

code(
    """
names = ["E-G", "E-H", "E-E-period", "E-E-hour", "JOINT"]
part = draw[adjusted & draw["estimator"].isin(names)]
view = part[SHOW].rename(columns={"truth": "own_truth"})
print(view.assign(L=L, k=K, delta=DELTA, rho=RHO).to_string(index=False))
""",
    "estimands",
)

md(
    """
## 7. Washout on E-B and E-D

The washout drops the first w hours of every epoch from E-B, E-C and E-D. At w = 0 the
treated mean carries more of the repayment than the control mean, so the contrast is a
mixture of the switch-on effect, the settled effect and the repayment. At w = k both arms are
settled and E-B targets tau_p. The first table prints the committed draw; the error column is
this one draw's estimate minus the estimator's own truth, and is not the bias. Figure 5 reads
the bias of E-B against w from the committed operating-characteristic table, with its flag
columns beside it.
""",
    "washout-md",
)

code(
    """
tbl = draw["estimator"].isin(["E-B", "E-C", "E-D"])
view = draw[tbl][SHOW].rename(columns={"truth": "own_truth"})
view["draw_error_vs_own_truth"] = view["estimate"] - view["own_truth"]
view = view.sort_values(["outcome", "estimator", "method", "w"])
print("One committed draw, estimate minus own truth (not the operating-characteristic bias):")
print(view.assign(L=L, k=K, delta=DELTA, rho=RHO).to_string(index=False))
eb4 = draw[adjusted & draw["w"].eq(4) & draw["estimator"].eq("E-B")
           & draw["method"].eq("jackknife")].iloc[0]
branch = tb.ship_rule(float(eb4["lower"]), float(eb4["upper"]), tb.SHIP_FLOOR)
print(f"{TAG} E-B jackknife, adjusted, w=4, estimand tau_p on retained hours: "
      f"estimate {eb4['estimate']:.6f}, interval ({eb4['lower']:.6f}, {eb4['upper']:.6f})")
print(f"{TAG} rule floor F = log(1 - 0.005) = {tb.SHIP_FLOOR:.6f}; branch on this draw: {branch}")
print("ABF_VALUE E-B jackknife adjusted w=4 "
      f"estimate={float(eb4['estimate'])!r} lower={float(eb4['lower'])!r} "
      f"upper={float(eb4['upper'])!r} branch={branch}")
sel = (oc_effect["series"].eq("opsd_2019") & oc_effect["L"].eq(L) & oc_effect["k"].eq(K)
       & oc_effect["delta"].eq(DELTA) & oc_effect["estimator"].eq("E-B")
       & oc_effect["method"].eq("jackknife"))
fig, axes = plt.subplots(1, 2, figsize=(11, 4.2), sharey=True)
used = []
for ax, outcome in zip(axes, ("adjusted", "unadjusted"), strict=True):
    for i, rho in enumerate((0.0, 0.5, 1.0)):
        part = oc_effect[sel & oc_effect["outcome"].eq(outcome) & oc_effect["rho"].eq(rho)]
        part = part.sort_values("w")
        assert part["B"].eq(B_OC).all() and len(part) == 4, f"E-B rows at rho {rho}"
        used.append(part)
        ax.errorbar(part["w"], part["bias"], yerr=part["bias_mc_se"], color=COLOURS[i],
                    marker="o", capsize=3, label=f"rho = {rho:g}")
    ax.axhline(0, color=PALETTE["muted"], linewidth=1)
    ax.set_xticks([0, 1, 2, 4])
    ax.set_xlabel("washout w (hours)")
    ax.set_title(f"{outcome} outcome")
axes[0].set_ylabel("bias against E-B's own truth (bars: 1 MC SE)")
axes[0].legend(loc="best")
fig.suptitle("E-B jackknife bias against washout: L = 6, k = 4, delta = 2%", fontsize=11)
fig.savefig(FIG / "fig5_eb_bias_by_washout.png", dpi=120)
plt.close(fig)
assert (FIG / "fig5_eb_bias_by_washout.png").stat().st_size > 0, "figure 5 non-empty"
cols = ["series", "L", "k", "w", "delta", "rho", "outcome", "estimator", "method", "B", "truth",
        "bias", "bias_mc_se", *FLAGS]
print("Figure 5 rows used (oc_effect.csv, series opsd_2019, L = 6, k = 4, delta = 0.02):")
print(pd.concat(used)[cols].to_string(index=False))
""",
    "washout",
)

md(
    """
## 8. The decision rule on tau_p, and what tau_0 and tau_1 add

The rule reads E-B at w = 4 = k. The committed draw falls on one branch; the rates at which
each branch fires over B assignment draws come from the operating-characteristic table
with B and their MC SEs, and the draw's branch is one outcome among them. tau_0 and tau_1
explain why an hour-level dashboard shows a larger reduction than the policy delivers. They
inform the decision and do not make it.
""",
    "decision-md",
)

code(
    """
cell_rule = (oc_effect["series"].eq("opsd_2019") & oc_effect["L"].eq(L) & oc_effect["k"].eq(K)
             & oc_effect["w"].eq(4) & oc_effect["delta"].eq(DELTA) & oc_effect["rho"].eq(RHO)
             & oc_effect["outcome"].eq("adjusted") & oc_effect["estimator"].eq("E-B")
             & oc_effect["method"].eq("jackknife"))
rule = oc_effect[cell_rule]
assert len(rule) == 1 and bool(rule["rule_registered"].iloc[0]), "one registered rule row"
cols = ["series", "L", "k", "w", "delta", "rho", "outcome", "estimator", "method", "B", "ship",
        "ship_mc_se", "hold", "hold_mc_se", "continue", "continue_mc_se", *FLAGS]
print(f"{TAG} branch rates of the rule, E-B jackknife, adjusted, w=4, tau_p (oc_effect.csv):")
print(rule[cols].to_string(index=False))
print(f"{TAG} committed draw, E-B jackknife, adjusted, w=4: branch {branch}")
adds = draw[adjusted & draw["estimator"].isin(["E-G", "E-H"])]
print(f"{TAG} what tau_0 (E-G) and tau_1 (E-H) add, adjusted, each against its own truth:")
print(adds[SHOW].rename(columns={"truth": "own_truth"}).to_string(index=False))
""",
    "decision",
)

md(
    """
## Two-minute version

X is the A/A rejection rate of E-A at L = 24 on the unadjusted outcome, the cell the first
prediction of the design specification names, read from the committed table.
""",
    "two-minute-md",
)

code(
    """
pick = (oc_aa["series"].eq("opsd_2019") & oc_aa["L"].eq(24) & oc_aa["outcome"].eq("unadjusted")
        & oc_aa["estimator"].eq("E-A") & oc_aa["method"].eq("iid_welch"))
cols = ["series", "L", "k", "w", "outcome", "estimator", "method", "B", "rejection",
        "rejection_mc_se", *FLAGS]
x_row = oc_aa[pick]
assert len(x_row) == 1, "one A/A row for E-A at L = 24, unadjusted"
print(x_row[cols].to_string(index=False))
# Round the table's decimal text half up, so a tie such as 0.5295 shows as 53.0%.
share = (Decimal(str(x_row["rejection"].iloc[0])) * 100).quantize(Decimal("0.1"), ROUND_HALF_UP)
print("Hours are not independent, and a treated hour leaves a trace in the next ones. "
      "A test that randomised by block and analysed by hour rejected a true null "
      f"{share}% of the time on real load data with no intervention at all. "
      "Analyse under the assignment you randomised, with the dependence it creates, "
      "and give carryover a washout.")
""",
    "two-minute",
)

BANNED = re.compile(r"\b(correct|incorrect|right|wrong)\b", re.IGNORECASE)
for i, cell in enumerate(cells, 1):
    hit = BANNED.search(cell["source"])
    if hit:
        raise SystemExit(f"banned word {hit.group(0)!r} in nbformat cell {i}")

parser = argparse.ArgumentParser(description="Build the Case 03 notebook from its steps.")
parser.add_argument("--out", type=Path, default=OUT, help="path of the notebook to write")
OUT = parser.parse_args().out
nb = nbf.v4.new_notebook(cells=cells)
nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
nb.metadata["language_info"] = {"name": "python"}
OUT.write_text(nbf.writes(nb), encoding="utf-8", newline="\n")
print(f"wrote {OUT} with {len(cells)} cells")
