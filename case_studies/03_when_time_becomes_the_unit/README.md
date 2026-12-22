<p align="center">
<picture>
<source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="../../.github/readme/dark/head-03-narrow.svg">
<source media="(max-width: 600px)" srcset="../../.github/readme/light/head-03-narrow.svg">
<source media="(prefers-color-scheme: dark)" srcset="../../.github/readme/dark/head-03.svg">
<img src="../../.github/readme/light/head-03.svg" width="100%" alt="Case 03: When time becomes the treatment unit. Can a team that can only switch an incentive on and off for a whole grid, in blocks of hours, tell whether it lowers load? Decision: continue; do not ship on this evidence and do not hold.">
</picture>
</p>

Read the [decision memo](decision_memo.md), the [data contract](data_contract.md) or the [notebook](analysis.ipynb).

> [!IMPORTANT]
> **Do not ship on this evidence and do not hold. The pre-declared rule, read on E-B at a washout of w = 4 hours, returns continue.** The estimate is −0.0116 (95% interval −0.0215 to −0.0016, log scale), and its upper limit sits above the floor F = −0.00501. E-B at w = 4 estimates the sustained effect over the retained hours only, the last two of each six-hour epoch, which fall on the same eight UTC clock hours every day.
>
> - The first reading, the dashboard comparison of treated and control hours, gave −0.0138 (95% interval −0.0174 to −0.0103), an interval that treats every hour as an independent trial.
> - Hours in an epoch share one coin, so on real load with no intervention the hour-level test (E-A, unadjusted outcome) rejected a true null in 53.0% of 2,000 draws at L = 24 (MC SE 1.1 points). Without a washout the epoch-level estimate (E-B at w = 0) has bias −0.00282 (MC SE 9.51e-05) against its own truth of −0.0100.
> - On the valid estimate the rule continues on the committed draw, and over 2,000 draws it ships in 15.7% (MC SE 0.8 points), holds in 0.1% (MC SE 0.1 points) and continues in 84.3% (MC SE 0.8 points).

> [!NOTE]
> The load is real German 2019 data. The incentive, its effect and its rebound are simulated, and no operator ran this experiment.
>
> The design, the estimators and the ship rule were frozen in the specification before any operating-characteristic rate was read (see `PREREGISTRATION.md`). The decision order in the fold below was written after the record run, and the fold says so.

Hours are not independent, and a treated hour leaves a trace in the next ones. A test that randomised by 24-hour block and analysed by hour rejected a true null 53.0% of the time on real load data with no intervention at all. Analyse under the assignment you randomised, with the dependence it creates, and give carryover a washout.

## The decision

The next step is the owner's choice of a longer run, shorter epochs or a different floor, because F is a proposed threshold. The case for waiting is power: the simulated sustained effect (−0.0101) lies below F, yet the ship branch fires in only 15.7% of draws. The rule stays on E-B because it is the pre-declared estimator, and E-C and E-D (M = 2L) at w = 4 also did not flag and reject their null more often (50.7% and 53.3% against 49.8%).

<details>
<summary>Seeds and ground truth</summary>

The committed draw is the case seed's own draw, shared by w = 0 and w = 4, and no seed was chosen by a property of its outcome. Its ground truth has tau_0 at −0.0202 on the log scale in every hour, the all-hours sustained effect at −0.0100 and the all-hours exit rebound at 0.00434.

</details>

<details>
<summary>Decision order, criteria and what would reverse the recommendation</summary>

This section was written on 2026-12-19, after the record run of 2026-12-10 and the band scores, so its decision order was fixed after the evidence was seen.

On the committed draw the epoch-level contrast at w = 0 is −0.0138 (95% interval −0.0224 to −0.00528, log scale) and lands on the ship branch, while the w = 4 interval lands on continue. The w = 0 branch is never used for the decision.

The criteria are applied in the order of the tables below, calibration before power, and an estimator whose A/A calibration or coverage carries a flag is left out of the recommendation whatever its power. E-B at w = 4 passes because three rows show no flag: the A/A coverage row at L = 6, the effect coverage row and the effect bias row (all in the committed-cell fold). Had any fired, the recommendation would be to read no branch and to redesign with a longer washout or longer epochs. The conditions that would withdraw the recommendation are in the [decision memo](decision_memo.md).

</details>

## How the failure happens

```mermaid
%% source: the Case 03 specification, sections 1, 3, 4 and 7; oc_case03.py (replicate_assignment, _iid_welch, ship_rule)
flowchart LR
    A["Switch whole system"] --> B["One coin per epoch"]
    B --> C["Hours share a coin"]
    C --> D["Hour-level interval too narrow"]
    A --> E["Treated hour leaves trace"]
    E --> F["Contrast mixes three effects"]
    D --> G["Epoch jackknife with washout"]
    F --> G
```

One system cannot be split into user arms, so the operator switches the incentive on and off for the whole grid in epochs of L hours, one fair coin each. Two failures follow at the hour level:

- Hours in an epoch share a coin and are serially dependent, yet the dashboard comparison treats every hour as an independent trial, so its interval is too narrow.
- Part of the energy a treated hour removes returns over the next k hours, so the hour-level contrast mixes the switch-on effect, the settled effect and the repayment and matches none of them.

Analysing by epoch repairs the first failure, and a washout of w = k hours repairs the second for the sustained effect.

## The experiment

1. The unit is the epoch, L consecutive hours that share one fair coin (the first and last epochs are 2L hours). The hour is the exposure and outcome unit.
2. The population is every hour of the real 2019 German load series (8,760 hours). In the simulated incentive a treated hour removes the share delta of its load, and the share rho of that energy returns over the next k hours.
3. The estimand is the sustained-policy effect tau_p, with the switch-on effect tau_0 and the exit rebound tau_1 as secondary estimands (defined in the first fold below).
4. Nine estimators, E-A to E-H (E-E has a period and an hour form), are compared. The decision uses E-B at w = k, the difference of hour-weighted means over retained hours with the delete-one-epoch jackknife and a two-sided 95% normal interval (critical value 1.959964).
5. The rule ships when the upper 95% bound on tau_p is at or below F = log(1 - 0.005), which is −0.00501 on the log scale and a sustained reduction of at least 0.5%, holds when the lower bound is above F and continues otherwise. F is a proposed threshold that the owner sets. The washout applies only where w < L, so the rule is scored only in cells with k < L. The committed cell is L = 6, k = 4, delta = 2%, rho = 0.5 on the baseline-adjusted outcome.

```mermaid
%% source: the Case 03 specification, sections 2 and 4 (decision rule, E-B row, jackknife_variance); oc_case03.py (BRANCH_CODES, ship_rule)
flowchart TD
    S["E-B estimate after washout"] --> J["Epoch jackknife interval"]
    J --> U{"Upper limit at or below floor?"}
    U -->|yes| SH["Ship"]
    U -->|no| H{"Lower limit above floor?"}
    H -->|yes| HO["Hold"]
    H -->|no| CO["Continue"]
```

The specification was frozen before any operating-characteristic rate was read. Its SHA-256 is recorded in `PREREGISTRATION.md`, and the specification itself is published byte-identical at the Case 03 release.

<details>
<summary>Units, estimands and the estimator table</summary>

| Unit | Definition |
|---|---|
| Eligibility unit | Every hour of the 2019 slice (8,760 hours); the first k hours have no full exposure history inside the year and are left out of the tau_0 and tau_p truths, and every hour stays in the estimators' data |
| Exposure unit | The hour, together with the assignments of the k hours before it (its exposure history) |
| Outcome-observation unit | The hour: y_t is the log of hourly load in MW |
| Analysis unit | Declared per estimator in the table below. The dashboard comparison uses the hour and does not declare it |

Epoch length takes the values L = 1, 2, 4, 6, 12 and 24 hours, each of which divides T = 8,760 (the epoch counts are in the first results table). The design costs two epochs per L against uniform L-hour epochs and is the optimal design of Bojinov, Simchi-Levi and Zhao for L-hour periods with one-period carryover, which holds whenever k (1, 2 or 4 hours) is at most L, and at hour resolution only when L = k. Cells with k > L are labelled extensions, with no optimality or variance bound claimed. Assignment dependence is by design, and outcome dependence is a property of the autocorrelated, seasonal 2019 series.

The three estimands are contrasts of potential outcomes, with Y_t(a) the log of load at hour t under assignment path a, which depends only on hour t and the k hours before it.

- tau_0, the switch-on effect, is the mean over hours t of the contrast between hour t treated and hour t control, with the k hours before it control: `Y_t(0, ..., 0, 1) - Y_t(0, ..., 0, 0)`. Under the simulated incentive it equals log(1 - delta) exactly in every hour.
- tau_1, the exit rebound, is the mean over hours and over j = 1 to k of the contrast between the j-th control hour after at least k treated hours and the never-treated outcome: `Y_{t+j}(1, ..., 1, 0_1..0_j) - Y_{t+j}(0, ..., 0)`. The single-hour rebound of the project plan is identified only at L = 1.
- tau_p, the sustained-policy effect with p = k, is the mean over hours after the first k of the contrast between k + 1 consecutive treated hours and k + 1 consecutive control hours: `Y_t(1, ..., 1) - Y_t(0, ..., 0)`. It is the lag-p effect of Bojinov, Simchi-Levi and Zhao with p = m = k.

The primary estimand is tau_p, because the programme lead asks what load looks like with the incentive always on. Each estimator is scored only against its own truth, the mean of its estimand's per-hour contrast over the hours it retains or qualifies in expectation, so the truth depends on L, k and w as well as on delta and rho. The all-hours value of each estimand is written beside it as a reference, over hours k + 1 to T with equal weight (to T - k for tau_1, because an exit needs its k following hours inside the year). The gap to the reference is reported and never scored as bias.

The metric is the log of hourly load in MW, after subtracting a baseline h, the hour-of-week mean of log load fitted on the 2018 slice and keyed on the Europe/Berlin local hour of week, so an epoch (a run of UTC hours) can straddle a local-day boundary. The 2017 and 2018 robustness rows fit h on the year before each.

| Id | Target | Null tested | Variance and dependence handled |
|---|---|---|---|
| E-A | tau_p, the target the dashboard comparison claims; labelled invalid for that target. At L = 1 treated and control hours share one exposure-history law, and the contrast is the switch-on mixture, reported as such | tau_p = 0 | IID two-sample, Welch form; hours treated as independent |
| E-B | tau_p over the retained hours, washout w | tau_p = 0 | Delete-one-epoch jackknife; the epoch is the unit |
| E-C | tau_p over the retained hours, washout w | tau_p = 0 | One-dependent epoch variance; allows dependence between adjacent epochs |
| E-D | tau_p, washout w, hour-level regression | tau_p = 0 | Bartlett HAC with M = L and M = 2L and a fixed-b critical value |
| E-E-period | tau_p over the hours of periods 2 to n_e, for k <= L | tau_p = 0 by the asymptotic test and the sharp null by the exact test | Design-based bound (Horvitz-Thompson), with an asymptotic and an exact test |
| E-E-hour | tau_p over hours k + 1 to T | tau_p = 0 by the asymptotic test and the sharp null by the exact test | Design-based; the paper's bound is claimed only at L = k |
| E-F | tau_p with each hour weighted by its exposure probability | tau_p = 0 | IID Welch form, and the one-dependent epoch variance |
| E-G | tau_0 | tau_0 = 0 | Epoch-level Welch and delete-one-epoch jackknife |
| E-H | tau_1 | tau_1 = 0 | One-dependent epoch variance (primary) and Welch |

- E-B, E-C and E-D share one point estimate on the same retained hours, which at w = 0 equals E-A's, so the four differ only in their intervals. E-B is a ratio of epoch sums, so a ratio-estimator term in its finite-sample bias is measured in the bias column.
- At w < k E-B is biased for tau_p over the retained hours, which is the incident that prediction P6 scores. Hu and Wager show that discarding hours after a switch changes the quantity being estimated, so E-B at a washout above zero is scored against tau_p over its retained hours.
- E-G and E-H use epoch-level variances only, the jackknife unit of E-G is the qualifying epoch, and a joint Bonferroni rectangle for (tau_0, tau_1) at 97.5% each is also reported.

</details>

## What the data shows

<p align="center">
  <picture><source media="(prefers-color-scheme: dark)" srcset="figures/fig4_aa_rejection_by_L-dark.png"><img src="figures/fig4_aa_rejection_by_L.png" width="720" alt="A/A rejection rate of the hour-level test (E-A) against epoch length L on real 2019 German load with no intervention: 5.4% at L = 1, rising to 53.0% at L = 24 on the unadjusted outcome and 67.1% on the adjusted outcome, while the epoch-level jackknife (E-B, w = 0) covers zero between 94.7% and 96.1% at every L on the adjusted outcome."></picture>
</p>
<p align="center"><em>Figure 4. A/A rejection rate of each variance strategy against epoch length L. Real 2019 series, no intervention, B = 2,000 assignment draws per L, operating-characteristic seed 2959726433.</em></p>

With no intervention a calibrated test rejects 5% of the time and an interval covers zero 95% of the time. The table sets E-A's rejection beside E-B's coverage of zero (w = 0, jackknife), with the MC SE in points in brackets, B = 2,000.

| L | Epochs | E-A rejection, unadjusted | E-A rejection, adjusted | E-B coverage of zero, unadjusted | E-B coverage of zero, adjusted |
|---|---|---|---|---|---|
| 1 | 8,758 | 5.4% (0.5) | 5.4% (0.5) | 94.7% (0.5) | 94.7% (0.5) |
| 2 | 4,378 | 15.7% (0.8) † | 16.4% (0.8) † | 94.8% (0.5) | 95.2% (0.5) |
| 4 | 2,188 | 32.4% (1.0) † | 34.0% (1.1) † | 95.6% (0.5) | 94.7% (0.5) |
| 6 | 1,458 | 40.2% (1.1) † | 40.1% (1.1) † | 94.6% (0.5) | 95.9% (0.4) |
| 12 | 728 | 41.6% (1.1) † | 57.4% (1.1) † | 95.4% (0.5) | 95.4% (0.5) |
| 24 | 363 | 53.0% (1.1) † | 67.1% (1.1) † | 95.2% (0.5) | 96.1% (0.4) |

† marks a rate flagged for sitting more than 3.0 MC SE from its nominal value.

The hour-level test sits at nominal at L = 1 and rejects a true null more often as L rises, while the epoch-level jackknife covers zero at close to 95% at every L.

<details>
<summary>Diagnostic evidence: design check, exit profile and four supporting figures</summary>

The design check compares the treated share of epochs with one half by an exact two-sided binomial test and flags below p = 0.001. In the committed draw 723 of 1,458 epochs were treated (49.6%), exact binomial p = 0.773, so the check did not flag.

![One week of 2019 load from 7 January with the epoch assignment shaded](figures/fig1_one_week_load_assignment.png)

*Figure 1. One week of load with the baseline-adjusted residual below. Real 2019 series, case seed 2794105013.*

![One estimate under five variance strategies](figures/fig2_one_estimate_five_intervals.png)

*Figure 2. The w = 0 estimate of the committed draw under five variance strategies, with the design-based Horvitz-Thompson bound of E-E-period below them.*

![Exit and switch-on profiles of the committed draw](figures/fig3_exit_switch_on_profiles.png)

*Figure 3. Mean residual load at offsets after each switch, against the same epoch positions with no switch. Committed draw, case seed 2794105013.*

The exit profile of the committed draw did not flag. None of the four epoch-level 95% intervals at offsets 1 to 4 excludes zero (offset 1, the largest, is 0.00719 with interval −0.00537 to 0.0198). The rebound is present by construction, so on one draw this diagnostic has too little power to rule carryover out. The washout w = 4 is set from the simulated carryover order k = 4, which is known here by construction, so w = k = 4 is an oracle benchmark that a real team would not have.

![Bias of E-B against washout w for rho 0, 0.5 and 1, adjusted and unadjusted](figures/fig5_eb_bias_by_washout.png)

*Figure 5. The bias moves from the mixture towards tau_p as the washout reaches the carryover order.*

</details>

<details>
<summary>Robustness: the A/A pattern repeats on the 2017 and 2018 real slices and on the surrogate</summary>

The same A/A cells ran on the 2017 and 2018 real slices (each with its baseline fitted on the year before it) and on the surrogate series, a smoke fixture shown as its validation row. The table gives E-A's rejection of the true null (MC SE between 0.5 and 1.1 points in every cell).

| L | 2017 unadjusted | 2017 adjusted | 2018 unadjusted | 2018 adjusted | Surrogate unadjusted | Surrogate adjusted |
|---|---|---|---|---|---|---|
| 1 | 5.2% | 5.6% | 4.5% | 5.8% | 4.9% | 4.3% |
| 24 | 55.2% | 67.2% | 53.7% | 70.0% | 53.5% | 65.6% |

E-B's coverage of zero (jackknife, w = 0, B = 2,000, every L and both outcomes) runs:

- on the real 2017 and 2018 rows from 94.2% (2017, L = 12, unadjusted outcome, MC SE 0.5 points) to 95.6% (2017, L = 6, adjusted outcome, and 2018, L = 1, unadjusted outcome, MC SE 0.5 points each);
- on the surrogate rows from 94.1% (L = 4, adjusted outcome, MC SE 0.5 points) to 95.8% (L = 1, adjusted outcome, MC SE 0.5 points).

</details>

## Operating characteristics

The harness runs B = 2,000 assignment draws per cell, so the Monte Carlo standard error (MC SE) of a rate is 0.49 points at 5% and at 95%. All rates are over assignment draws on the real 2019 series and are conditional on that year.

- MC SEs are in brackets in points, and biases, truths and half-widths are on the log scale to three significant figures.
- A test is one coverage rate or one rejection rate with a nominal value (95% for coverage, 5% for the rejection of a true null), so a results row carries up to two tests. A result more than 3.0 MC SE from its nominal or analytic value is flagged (the [data contract](data_contract.md) gives the flag columns).

### Branch rates in the committed cell

The committed cell has 1,458 epochs and 0.0% of draws excluded in every row. Rule branch rates for E-B (B = 2,000; MC SE in points in brackets):

| Estimator | Ship, % | Hold, % | Continue, % |
|---|---:|---:|---:|
| E-B, w = 0, the incident, never used for the decision | 44.4% (1.1) | 0.0% (0.0) | 55.6% (1.1) |
| E-B, w = 4, the rule's estimator | 15.7% (0.8) | 0.1% (0.1) | 84.3% (0.8) |

In the committed cell the truth clears the floor, so the ship rates are power and show no wrong decision (on the committed draw E-A and E-B at w = 0 read ship at upper limits −0.0103 and −0.00528, against F = −0.00501). The wrong decision appears where the rebound is full. At L = 6, k = 4, delta = 5% and rho = 1 the sustained effect is −2.64e-04 over the hours E-B retains at w = 4 (1.62e-04 at w = 0), both above F. The ship branch fires in 56.7% of draws at w = 0 (MC SE 1.1 points) against 0.15% at w = 4 (MC SE 0.09 points), B = 2,000.

The w = 4 ship rate of 15.7% sits well under the 49.8% of draws that reject tau_p = 0 at the 5% two-sided level. The w = 0 rate of 44.4% is higher because the biased estimate overstates the reduction and its interval is narrower (mean half-width 0.00855 against 0.00996 at w = 4).

The other estimands in the same cell:

- E-G (tau_0, jackknife) covers its truth in 94.5% of draws (MC SE 0.5 points), with on average 364.1 qualifying epochs in the first arm and 364.4 in the second.
- E-H (tau_1, one-dependent variance) covers its truth in 95.0% (MC SE 0.5 points), with on average 364.1 and 364.4 qualifying epochs.
- The joint rectangle covers in 96.5% (MC SE 0.4 points) and carries a flag, because it sits more than 3.0 MC SE above 95%, the conservative direction for a Bonferroni rectangle.

<details>
<summary>Eight predictions, 18 band rows, 18 hits: the verdicts</summary>

Eight predictions were frozen before any rate was read. Every one that carries a band scored a hit (18 band rows, 18 hits, 0 misses, scored on 2026-12-10), split as P2 one, P3 two (the floor and the logged P3b), P4 three, P5 six, P6 three, P7 one and P8 two. P1 is an identity test with no band and passes as `tests/unit/test_time_block.py::test_p1_identity`, green in CI at the record commit c68286236ac5.

| Id | Cell | Prediction | Value (MC SE) | Verdict |
|---|---|---|---|---|
| P1 | Hour units, complete randomisation, a test fixture outside the grid | The delete-one-hour jackknife variance equals the Welch variance times (n - 1)/(n - 2) | pass | pass (identity test) |
| P2 | E-A, A/A, L = 1, adjusted | Rejection inside 3.5% to 6.5% | 5.4% (0.5 points) | HIT |
| P3 | E-A, A/A, L = 24, unadjusted | Rejection at or above 25% (the plan's threshold of above 10% is logged as P3b) | 53.0% (1.1 points) | HIT |
| P4 | E-B, A/A, w = 0, adjusted, L = 6, 12, 24 | Coverage of zero inside 93% to 97% | 95.9%, 95.4%, 96.1% (0.4, 0.5, 0.4 points) | HIT |
| P5 | E-D, M = L, A/A, w = 0, adjusted, L = 6, 12, 24 | Coverage of zero inside 87% to 92% | 89.9%, 89.2%, 89.5% (0.7, 0.7, 0.7 points) | HIT |
| P5 | E-D, M = 2L, same cells | Coverage of zero inside 90.5% to 94.5% | 93.7%, 92.7%, 93.5% (0.5, 0.6, 0.6 points) | HIT |
| P6 | E-B, L = 6, k = 4, rho = 0.5, delta = 2%, w = 0, adjusted | Bias divided by E-B's truth inside +0.20 to +0.40, and the bias more than 2.58 MC SE from zero | Ratio 0.281 (MC SE 0.00949, from unrounded values); bias −0.00282 (MC SE 9.51e-05), 29.6 MC SE from zero | HIT |
| P6 | Same cell, w = 4 | Bias within 2.58 MC SE of zero | Bias 1.01e-04 (MC SE 1.10e-04), 0.918 MC SE from zero | HIT |
| P7 | E-E-period, asymptotic test, 135 effect cells with k <= L | Coverage of tau_p at or above 94.0% in at least 95% of the cells | 135 of 135 cells; lowest cell coverage 95.0% (the lowest of the 135 cells); mean cell MC SE 0.4 points | HIT |
| P8 | E-G and E-H joint rectangle, k <= L, L >= 6, 81 cells | Joint coverage at or above 93% in at least 95% of the cells | Primary row: 81 of 81 cells, mean cell MC SE 0.4 points. Alternative row: 81 of 81 cells, mean cell MC SE 0.4 points | HIT (primary row), HIT (alternative row) |

P6 says that at w = 0 the epoch-level estimate overstates the sustained reduction (bias and truth are both negative) and that at w = 4 the bias is within noise of zero.

</details>

<details>
<summary>Committed cell: A/A calibration, the incident at w = 0 and the repair at w = 4</summary>

A/A calibration at L = 6 (E-E-period and E-F do not depend on the washout, and E-F is shown at k = 4):

| Strategy | A/A rejection | A/A coverage of zero | Flag |
|---|---|---|---|
| E-A, IID Welch | 40.1% (1.1) | 59.9% (1.1) | Flagged |
| E-B, jackknife, w = 0 | 4.2% (0.4) | 95.9% (0.4) | Did not flag |
| E-B, jackknife, w = 4 | 4.1% (0.4) | 96.0% (0.4) | Did not flag |
| E-C, one-dependent, w = 0 | 4.1% (0.4) | 96.0% (0.4) | Did not flag |
| E-D, HAC, M = L, w = 0 | 10.2% (0.7) | 89.9% (0.7) | Flagged |
| E-D, HAC, M = 2L, w = 0 | 6.4% (0.5) | 93.7% (0.5) | Did not flag |
| E-E-period, design-based bound | 3.7% (0.4) | 96.3% (0.4) | Did not flag |
| E-F, Welch | 48.2% (1.1) | 51.9% (1.1) | Flagged |
| E-F, one-dependent | 4.5% (0.5) | 95.6% (0.5) | Did not flag |

The next table gives each strategy at w = 0 against its own truth. Power is the rejection of its own null at the 5% two-sided level where the truth is not zero, and the truth column gives the gap to the all-hours reference of −0.0100 in brackets (from unrounded values).

| Strategy, w = 0 | Truth (gap) | Bias (MC SE) | Coverage of truth | Half-width | Power (rejection of its own null) |
|---|---|---|---|---|---|
| E-A, IID Welch | −0.0100 (0) | −0.00282 (9.51e-05) | 47.9% (1.1) | 0.00353 | 98.3% (0.3) |
| E-B, jackknife | −0.0100 (0) | −0.00282 (9.51e-05) | 90.6% (0.7) | 0.00855 | 84.6% (0.8) |
| E-C, one-dependent | −0.0100 (0) | −0.00282 (9.51e-05) | 90.9% (0.6) | 0.00852 | 85.1% (0.8) |
| E-D, HAC, M = L | −0.0100 (0) | −0.00282 (9.51e-05) | 82.7% (0.8) | 0.00700 | 91.2% (0.6) |
| E-D, HAC, M = 2L | −0.0100 (0) | −0.00282 (9.51e-05) | 87.4% (0.7) | 0.00781 | 87.9% (0.7) |
| E-E-period, bound, asymptotic test | −0.0100 (−2.95e-08) | 1.57e-04 (1.91e-04) | 96.3% (0.4) | 0.0174 | 19.3% (0.9) |
| E-F, Welch | −0.0100 (−2.15e-05) | 1.49e-04 (1.41e-04) | 52.0% (1.1) | 0.00437 | 83.0% (0.8) |
| E-F, one-dependent | −0.0100 (−2.15e-05) | 1.49e-04 (1.41e-04) | 95.6% (0.5) | 0.0127 | 33.9% (1.1) |

On the exact test of E-E-period (the sharp null, B = 200, the first 200 replicates, with 999 resamples), the A/A rejection at L = 6 on the adjusted outcome is 3.5% (MC SE 1.3 points). The residual SD of the 2019 series, adjusted and unadjusted, is 0.0842 and 0.181 (log scale).

At w = 0 the bias and the coverage of E-A to E-D are flagged, and so is the coverage of E-F with the Welch variance, while E-E-period and E-F with the one-dependent variance did not flag. At w = 4, E-B, E-C and E-D target tau_p over the hours after the washout. Their truth is −0.0101, with a gap to the all-hours value of −8.57e-05 (from the unrounded truths), and none of those rows flagged.

| Strategy, w = 4 | Bias (MC SE) | Coverage of truth | Half-width | Power (rejection of its own null) |
|---|---|---|---|---|
| E-B, jackknife | 1.01e-04 (1.10e-04) | 96.0% (0.4) | 0.00996 | 49.8% (1.1) |
| E-C, one-dependent | 1.01e-04 (1.10e-04) | 95.6% (0.5) | 0.00992 | 50.7% (1.1) |
| E-D, HAC, M = L | 1.01e-04 (1.10e-04) | 93.7% (0.5) | 0.00913 | 56.8% (1.1) |
| E-D, HAC, M = 2L | 1.01e-04 (1.10e-04) | 94.8% (0.5) | 0.00955 | 53.3% (1.1) |

E-B at w = 4 retains the last two hours of each six-hour epoch, about one third of hours, so it estimates the sustained effect only over those hours. After the first epoch they fall on the same eight UTC clock hours every day, and the small gap to the all-hours truth holds only because the simulated effect is constant across hours.

</details>

<details>
<summary>Flags: 199 of 852 A/A tests flagged, none of them for E-B at w = 4</summary>

The table counts the rows of the real 2019 series that carry each flag, summed over the outcomes and variance methods of each estimator, with the washouts that carry them in brackets, and zero means that no row of that estimator carries the flag. The A/A table has 510 rows and 852 tests, and the effect table 7,038 tests.

| Estimator | A/A table, coverage flags | Effect table, coverage flags | Effect table, bias flags |
|---|---|---|---|
| E-A | 10 (w = 0) | 306 (w = 0) | 204 (w = 0) |
| E-B | 0 | 186 (w = 0: 134, w = 1: 43, w = 2: 9, w = 4: 0) | 318 (w = 0: 204, w = 1: 89, w = 2: 25, w = 4: 0) |
| E-C | 0 | 189 (w = 0: 135, w = 1: 45, w = 2: 9, w = 4: 0) | 318 (w = 0: 204, w = 1: 89, w = 2: 25, w = 4: 0) |
| E-D | 41 (w = 0: 16, w = 1: 11, w = 2: 9, w = 4: 5) | 1,283 (w = 0: 552, w = 1: 370, w = 2: 244, w = 4: 117) | 636 (w = 0: 408, w = 1: 178, w = 2: 50, w = 4: 0) |
| E-E-period | 0 | 6 (w = 0) | 0 |
| E-F | 36 (w = 0) | 324 (w = 0) | 0 |
| E-G | 0 | 0 | 54 (w = 0) |
| E-H | 0 | 0 | 54 (w = 0) |
| Joint rectangle | 25 (w = 0) | 233 (w = 0) | 0 |
| Table total (meta.flags) | 199 of 852, 2.3 expected if nominal | 2,527 of 7,038, 19.0 expected if nominal | not part of the meta.flags total |

- In the A/A table the rejection flag counts equal the coverage flag counts for E-A, E-D and E-F, and 6 bias flags each fall on E-G and E-H (w = 0). Both are ratio-type estimators whose qualifying sets are tied to position (an epoch qualifies only when the epoch before it was control), so the baseline contrast across groups has a non-zero design expectation in small samples, which gives a finite-sample A/A bias.
- The robustness table flagged 659 of 2,412 tests (6.5 expected by chance if every rate sat at nominal). The coverage flag counts are 30 for E-A, 156 for E-D, 2 for E-E-period, 108 for E-F and 67 for the joint rectangle, and the rejection flag counts are 30, 156, 2 and 108 for the first four.

The counts can be checked row by row in `results/case03/oc_aa.csv`, `oc_effect.csv` and `oc_robustness.csv`.

</details>

## Decision blockers

A ticked item blocks only the reading it names. None blocks the rule on E-B at w = 4, so rule 2 (no decision) does not apply and the rule's own branch, continue, stands.

- [ ] Assignment issue unresolved (none: one fair coin per epoch, and the check did not flag)
- [ ] Exposure measurement issue unresolved (none: the exposure history is a known function of the assignments)
- [ ] Outcome logging issue unresolved (none: the fetch script stops if the slice lacks 8,760 consecutive UTC hours or a load value)
- [ ] Missingness may be differential (no: the slice has no missing hours and the incentive removes no rows)
- [ ] Guardrail breach or guardrail unmeasurable (not applicable: the case has no guardrail metric)
- [ ] Duration insufficient for delayed outcomes (no: the simulated carryover of k hours is shorter than the epoch in the committed cell)
- [ ] Metric denominator is a post-treatment quantity (no: the metric is the log of hourly load)
- [x] The analysis unit differs from the randomisation unit for E-A, which blocks any reading of the hour-level interval. The rule reads E-B, whose analysis unit is the epoch.
- [x] The exit profile cannot rule carryover out, and the simulated rebound biases E-B at w = 0, so the washout stays. This blocks any estimate that pools post-switch hours with settled hours, which E-B at w = 4 does not.
- [x] The carryover order is assumed. It is known by construction here, so the washout w = k is an oracle benchmark that covers it, and this blocks any claim for a carryover that outlasts k. In practice the order is estimated or bounded, and Bojinov, Simchi-Levi and Zhao give a test of it.
- [x] Every rate is conditional on one realised year, 2019. This blocks any statement beyond that year, and the rule is read within it.

## Limits

> [!WARNING]
> The washout repairs the bias only when it is at least as long as the carryover. Carryover here is simulated with a known order k = 4 and w = 4, and no cell tests a carryover that outlasts the washout, where E-B would be biased as it is at w = 0.

The case also assumes no anticipation (an hour does not respond to future assignments), covers one country and does not re-fit the baseline h, which comes from 2018. The limitations are:

- The sustained effect and the 0.5% floor are averages of hourly log ratios, so they weight every hour equally and are not a percentage reduction in total energy.
- E-D is labelled fixed-b, yet at these bandwidth ratios its critical values are within 0.02 of the normal value, so it behaves as a short-lag Newey-West interval with a design-driven understatement of variance. Its theory (Kiefer and Vogelsang, 2005) need not hold for a randomly signed, fixed seasonal series, and its cubic critical values are extrapolated below b = 0.02, so its calibration is an empirical question that the A/A rows answer.
- The number of qualifying epochs for E-G and E-H falls as L rises, and in the extension cells as k rises against L.
- The direction of the error of a standard analysis is not general: Blanchet, Glynn, Johari, Wu and Xing report a setting in which it overestimates the variance, while the understatement measured here comes from positive dependence inside an epoch, a mechanism not checked against the body of that paper.
- P3 is a one-sided floor, P1 is an identity, and P7 and P8 count cells that share assignment draws and rest on conservative bounds, so a high hit rate is weak evidence of calibration. P2, P4, P5 and P6 are the rows that discriminate.
- Draft-code rehearsals and a timing pilot ran before the freeze, and the band of P5 was set after synthetic checks, so the predictions are disclosed in advance and the case makes no claim that the test was blind.
- The E-E variance bound was transcribed from an extracted preprint and checked by enumeration at small sample size, not against the typeset journal version, so its result numbering is left out of this document and unverified.
- The incentive effect is deterministic, multiplicative and identical in every hour, so the tables show how the estimators handle assignment dependence and carryover on one real series and give no expected performance on a real programme.
- The ship rule uses the upper limit of a two-sided 95% interval, which is a one-sided 97.5% bound, and some item labels and dates in the frozen specification are inconsistent without changing any estimand or prediction.
- The package could move, which the sha256 in the manifest would detect. Source details (section and table numbers, event dates and the body of one cited paper) are checked before publication and none is relied on above.

## Reproduce

The real-data path starts from a clean clone and the OPSD package file `time_series_60min_singleindex.csv`, downloaded by the author (the DOI is in Sources). Fetch each of the four years, then run the harness and the committed cell:

```
for year in 2016 2017 2018 2019; do
  uv run python scripts/fetch_opsd.py --year $year --source time_series_60min_singleindex.csv --out data/raw/opsd --manifest data/manifests/case03_$year.json
done
uv run abf oc case03
uv run abf run case03
```

- `uv run abf oc case03` is the record run on the fetched real series, made on the author's machine. It took 16,001.6 seconds (4.4 hours) with 4 jobs, as stated in `results/case03/oc_meta.json`. Without the fetched file it stops with a message naming the fetch script.
- `uv run abf run case03` computes the committed cell at w = 0 and w = 4 on the fetched 2019 slice, writes `results/case03/run_cell.csv` and then executes `analysis.ipynb` in place, which prints the values of the committed draw. Without the fetched slice it stops before the notebook.
- The workflow `.github/workflows/oc.yml` re-runs the record command at the same commit on a CI runner as an independent reproduction and never commits its tables. A comparison on the author's machine checked seven such reproductions against the committed tables, and all seven agreed. It treats keys, integers and labels as exact, the rates (coverage, rejection, ship, hold, continue and the excluded share) as equal to ten significant digits and the other floats as equal within a small relative tolerance.

The two surrogate smoke commands below run from a clean clone with no download. They check that the code path runs on the calibrated surrogate, and their output matches no number on this page:

```
uv run abf simulate case03 --synthetic
uv run abf oc case03 --synthetic
```

<details>
<summary>Data provenance and the simulated incentive: real series, simulated treatment</summary>

The series is real and the intervention is simulated.

- The real series is Open Power System Data, Data Package Time series, version 2020-10-06 (DOI 10.25832/time_series/2020-10-06), file `time_series_60min_singleindex.csv`, column `DE_load_actual_entsoe_transparency` ("Total load in Germany in MW as published on ENTSO-E Transparency Platform"), the 2019 slice of 8,760 hourly rows. The sha256 of the downloaded file is `6a7f2bc571314cbf9c321cc03437691cd4be95c3a6f075e60ff99e8035c704c8` and the sha256 of the 2019 slice is `c6b8bc83fa083dcebb670c4cb12af2276e867072b3e5e262950aba943a873509`.
- The manifests, one per year, are listed in the [data contract](data_contract.md). The build keeps `case03.json` for the 2018 slice, which departs from the specification's wording that names it as the manifest of the analysed year.
- Attribution, as the package page asks: Open Power System Data. 2020. Data Package Time series. Version 2020-10-06. https://doi.org/10.25832/time_series/2020-10-06. Primary data come from various sources. The package page, read on 2026-11-10, states no licence.

No raw slice is committed, and `scripts/fetch_opsd.py` stops if its row-count, unique-hour or missing-value assertions fail (see the data contract). The surrogate behind `uv run abf simulate case03 --synthetic` is an hour-of-week profile plus an AR residual fitted on the 2018 slice. It is a smoke fixture so that a fresh clone runs with no download, and its validation row is in the robustness table above.

The seeds were drawn as random 32-bit numbers on 2026-11-10 before any output existed: case seed 2794105013, operating-characteristic seed 2959726433 and surrogate seed 779691570. Replicate r of the operating-characteristic run draws its assignment from a sequence keyed on the seed and on (L, r), so every estimator and cell at one L sees the same assignment paths.

The simulated intervention is a deterministic function of load and assignment with no fresh noise. The returned share rho comes back with geometric weights, so that repayments from adjacent treated hours add:

`x_t(a) = l_t (1 - delta a_t) + rho delta sum_{j=1..k} g_j l_{t-j} a_{t-j}`, with `g_j` proportional to gamma^j, the weights summing to 1, and gamma = 0.5. Here l_t is the observed 2019 load, taken as the never-treated potential outcome, and assignments before hour 1 are control.

- The grid is delta in {1%, 2%, 5%} and rho in {0, 0.5, 1}, and rho = 0 is included because the field evidence in Sources found no shifting from the peak-price treatment.
- Every hour of a treated epoch is treated, and a variant on designated high-load hours is deferred and not tested.
- For the magnitude, Burkhardt, Gillingham and Kopalle (Management Science 69(12), 2023) report a 14% reduction in household consumption in the peak hours of the hottest days under critical peak pricing. A participating-load share s maps the grid to that figure through delta = 0.14 s, as an illustration of scale only.

</details>

<details>
<summary>Sources: five papers and one data package</summary>

- Bojinov, Simchi-Levi, Zhao. Design and Analysis of Switchback Experiments. Management Science 69(7), 2023, 3759 to 3777, DOI 10.1287/mnsc.2022.4583. Supports the design (two longer end epochs), the m-carryover assumption, the lag-p effect behind tau_p, the Horvitz-Thompson estimator and variance bound used in E-E, and the test of the carryover order. Read on 2026-11-10 from arXiv 2009.00148v4, whose extracted text garbles some labels; the journal version is unverified.
- Hu, Wager. Switchback Experiments under Geometric Mixing. arXiv 2209.00197, v5 of 21 September 2026. Supports the statement that a difference-in-means estimator with burn-in periods targets a filtered average treatment effect over the non-burn-in periods, so discarding hours after a switch changes the quantity estimated. Read from the v5 PDF through text extraction (the first 100,000 of 174,052 characters).
- Kiefer, Vogelsang. A New Asymptotic Theory for Heteroskedasticity-Autocorrelation Robust Tests. Econometric Theory 21(6), 2005, 1130 to 1164. Supports the fixed-b critical values of E-D. The cubic used here matches the Bartlett critical values of the author manuscript; the published table is unverified.
- Burkhardt, Gillingham, Kopalle. Field Experimental Evidence on the Effect of Pricing on Residential Electricity Conservation. Management Science 69(12), 2023, 7784 to 7798; working paper NBER 25576 (2019). Supports the field anchor for the magnitude (a 14% reduction in the peak hours of the hottest days) and the finding of no load shifting from the peak-price treatment.
- Open Power System Data. Data Package Time series, version 2020-10-06, https://doi.org/10.25832/time_series/2020-10-06. Supports the series: the file, the column and its description, and the coverage.
- Blanchet, Glynn, Johari, Wu, Xing. Conservative Inference in Switchback Experiments. AISTATS 2026, PMLR 300, 2422 to 2430. Supports the statement that the direction of the error of a standard analysis is not general, since in one setting the standard approaches overestimate the variance; the understatement measured here comes from positive dependence inside an epoch. Abstract read on 2026-11-11; body not verified.


</details>
