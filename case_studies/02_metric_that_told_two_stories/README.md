<p align="center">
<picture>
<source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="../../.github/readme/dark/head-02-narrow.svg">
<source media="(max-width: 600px)" srcset="../../.github/readme/light/head-02-narrow.svg">
<source media="(prefers-color-scheme: dark)" srcset="../../.github/readme/dark/head-02.svg">
<img src="../../.github/readme/light/head-02.svg" width="100%" alt="Case 02: The case of the ranking that's gone rank. What does a ratio metric actually estimate? Decision: do not ship the ranking change as an engagement gain.">
</picture>
</p>

Read the [decision memo](decision_memo.md), the [data contract](data_contract.md), the notebook [`analysis.ipynb`](analysis.ipynb), the [large-variant check](large_variant_check.md) or the blog posts [part I](https://blog.adimendelowitz.dev/ab-test-forensics/two-faced-metric-part-1.html) and [part II](https://blog.adimendelowitz.dev/ab-test-forensics/two-faced-metric-part-2.html).

> [!IMPORTANT]
> **Do not ship the ranking change as an engagement gain.**
>
> - The team's dashboard reading is a rise in click-through rate from 0.0904 to 0.0952 (+5.37%, naive 95% interval +5.07% to +5.66%, p far below 0.001) on the selected illustrative draw, seed 20261002.
> - The ranking change removed in-views that carried few clicks, so in-views per user fell from 170.8 to 161.7 (−5.29%) and the rate rose while clicks per eligible user moved from 15.43 to 15.40 (−0.21%, 95% interval −1.53% to +1.12%). The user-level interval is also 1.49 times as wide as the impression-level one.
> - On the valid estimate the rule lands in row 5, because the gain is not shown to exceed the +0.5% floor. The simulated negative-feedback guardrail passes at its +5% margin (−9.82%, 95% interval −11.79% to −7.81%).

> [!NOTE]
> This is a simulated experiment on real reading behaviour. Baselines are drawn with replacement from the observed aggregates of 15,143 active EB-NeRD readers. The treatment, its effect, the dashboard reading and the guardrail are simulated. In this harness an eligible user is a resampled active reader, so clicks per eligible user (E1) is measured as clicks per resampled active reader.

## The decision

- The dashboard's E2 lift is a valid statement about impression-weighted click-through, but the product lead's question concerns clicks per user.
- A team that wants the change for efficiency, such as serving cost per impression, needs its own rule and floor, which this case does not supply.

What would change the decision is an E1 lower bound above +0.5% with the guardrail passing, from an experiment sized for it. 57,600 resampled draws per arm give 0.81 and 0.82 probability of that outcome (two runs of B = 2,000, MC SE 0.0087 and 0.0086) under a true +2.5% gain. That figure comes from resampling the 15,143-user base with replacement (3.80 draws per user per arm), so it describes the harness and gives no sizing for real traffic.

The case teaches that when the treatment moves the denominator of a ratio metric, the ratio can rise while the quantity the decision is about stays put, and that variance estimates must follow the assignment design, so the analysis aggregates or resamples by the independent draw.

## How the failure happens

```mermaid
flowchart LR
  %% source: src/abforensics/simulation/ranking_incident.py (simulate_draws L773, old-tier suppression docstring L20); src/abforensics/metrics/ratio.py (ratio_of_sums L249, naive_event_rate L347); src/abforensics/inference/means.py L21
  A[Users randomised] --> B[Ranking change suppresses old-tier in-views]
  B --> C[Fewer in-views per user]
  B --> D[Clicks per user about flat]
  C --> E[Clicks over in-views rises]
  D --> E
  D --> F[Decision metric: clicks per eligible user]
  E --> G[Dashboard rate, impression-level variance]
  E --> H[Same rate, user-level delta variance]
```

Click-through rate is clicks per user divided by in-views per user, an accounting identity. The ranking change suppresses old-tier in-views, which carry few clicks, so the denominator falls while clicks per user stay flat and the ratio rises. Causes are attributed only through the component scenarios under "What the data shows".

The dashboard comparison divides all clicks by all impressions and treats every impression as an independent trial, although sampled user draws were randomised. Across 400 A/A splits of the real users (about 7,570 users per arm), the naive test rejects a true null at nominal 5% in 16.8% of splits (MC SE 1.9 points), against 4.5% for the delta method (MC SE 1.0 point). The no-effect simulation resamples the same users at 57,600 draws per arm, and there the naive test rejects in 16.5% (MC SE 0.8 points).

<details>
<summary><b>Calibration, run selection and ground truth: the ratio of 1.5 rests on 1.48 and 1.49, and the committed draw is a selected one</b></summary>

- In the simulation's ground truth, the removal alone costs 2.44% of clicks per user and the +2.5% click lift offsets it (−0.001% combined). The guardrail also passes at the +3% re-read.
- The ratio of 1.5 rests on 1.48 (delta-to-naive standard-error ratio across the 400 A/A splits) and 1.49 (interval widths on the committed draw).
- Inverting a rejection rate through the normal quantile gives a smaller ratio in both cases. The base's 16.8% implies 1.42 (Clopper-Pearson 1.30 to 1.56, which contains 1.48). Scenario A's naive Type I error of 16.5% at 57,600 per arm (MC SE 0.8 points) implies 1.41 (1.36 to 1.47, below 1.48). This 1.41 is a different quantity from the 1.41 by which the guardrail's standard error was overstated in the sizing input.
- A standard-normal delta statistic with a ratio of 1.48 would give a naive Type I error of 18.5%, above scenario A's Clopper-Pearson 95% interval of 14.9% to 18.2%.
- Scenario A's naive statistic is the delta statistic times the ratio of their standard errors, which is nearly constant (median 1.47, 1st to 99th percentile 1.45 to 1.49). A standard-normal delta statistic with the median ratio of 1.472 would give 18.3%, applying it to the 2,000 simulated delta statistics gives 16.3%, and each replicate's own ratio gives the measured 16.5% by construction.
- The delta statistic's standard deviation is 0.97 (Monte Carlo SE 0.015, about 1.8 SEs below 1), marginal evidence of a departure from the standard-normal reference, whose source this simulation does not identify.

</details>

## The experiment

| Unit | Definition |
|---|---|
| Randomisation unit | In the incident being simulated: user, by deterministic hash of user id at first eligibility. In the harness: the draw. Each arm is a set of independent draws with replacement from the 15,143-user base, the treatment arm size is Binomial(115,200, 0.5) and the control arm takes the remaining draws, so a population user may appear in both arms |
| Eligibility unit | User with at least one logged page view in the week (EB-NeRD logs a page view only when an article is opened), fixed by the user's observed rows and independent of the arm |
| Exposure unit | Impression: an in-view article, one item rendered in the viewport for at least one second. This is finer than the randomisation unit |
| Outcome-observation unit | Impression (click or no click) and user (clicks from first eligibility to the end of the split week) |
| Analysis unit | Draw, declared. The dashboard's analysis unit is the impression, undeclared |
| Clustering unit | Draw: every impression belongs to exactly one draw, and a draw's impressions share that user's propensity |

Three estimands are stated side by side. Each answers a different question and the case does not rank them.

- E1, the decision estimand, is clicks per eligible user, E[C(1)] − E[C(0)], reported as an absolute difference and a relative lift, with a Welch interval and a delta-method interval on the log ratio. The control level is 15.43 in the committed draw, against 15.40 in the treatment arm.
- E2, the dashboard's estimand, is platform-level click-through rate, an impression-weighted rate that answers questions about ad load or impression efficiency. The control level is 0.0904 in the committed draw, against 0.0952 in the treatment arm.
- The valid E2 estimator is the ratio of arm sums with a user-level delta-method variance (Deng, Knoblich and Lu 2018), cross-checked by a draw-level bootstrap (Efron and Tibshirani 1993) and a delete-one-user jackknife. The pooled two-proportion z-test over impressions is kept in the package as `naive_event_rate` so that the case can show it.
- E3 is the mean user-level click rate among users with at least one impression, with a control level of 0.1012 in the committed draw against 0.1056 in the treatment arm. Each user weighs the same, so light users count for more than in E2. The treatment never removes a user's last impression, so the conditioning set is the same in both arms, a simplification.

The rule was fixed before the illustrative draw was selected, and its rows are checked in order:

```mermaid
flowchart TD
  %% source: decision-rule table below, rows 1 to 5
  Q1{Guardrail breached?}
  Q1 -->|yes| R1[Do not ship]
  Q1 -->|no| Q2{Open blocker or guardrail inconclusive?}
  Q2 -->|yes| R2[No decision]
  Q2 -->|no| Q3{Upper bound below zero?}
  Q3 -->|yes| R3[Do not ship: engagement loss]
  Q3 -->|no| Q4{Floor cleared, guardrail passes?}
  Q4 -->|yes| R4[Ship]
  Q4 -->|no| R5[Do not ship: gain unproven]
```

| Order | Condition | Action |
|---|---|---|
| 1 | The negative-feedback guardrail breaches | Do not ship |
| 2 | Any open decision blocker, or the must-pass guardrail inconclusive | No decision; investigate first |
| 3 | Upper bound of the 95% interval on relative lift in clicks per eligible user below 0 | Do not ship: engagement loss |
| 4 | Lower bound above +0.5% and the guardrail passes | Ship |
| 5 | Otherwise | Do not ship: the engagement gain is not shown to exceed the +0.5% floor |

- An open decision blocker is an unresolved problem in assignment, exposure measurement, outcome logging, differential missingness, guardrail measurement or delayed-outcome duration that would make E1 or the guardrail unreadable. A post-treatment denominator on E2 or E3 is a metric caveat that the rule does not read.
- The +0.5% floor is the minimum relative engagement lift that justifies the new ranking's serving cost. The product lead set it as a stated input of the fictional setting, and no break-even was derived.
- The guardrail is negative-feedback actions per eligible user, margin +5% relative, and it must pass. It passes when the upper 95% bound is at or below the margin, breaches when the lower bound is above it and is inconclusive otherwise.
- Every bound the rule reads is an end of the two-sided 95% interval, so each one-sided row is a test at the 2.5% level and conservative by construction.

### Data provenance

#### Base population

- Baseline outcomes are observed EB-NeRD aggregates resampled with replacement (115,200 draws, which is 3.80 per population user per arm), and the treatment potential outcomes are simulated on the same users' rows. Coverage is measured against the finite population's own truth, and every figure at a size above 15,143 per arm sits in this resampling world.
- The base is the EB-NeRD small variant (Ekstra Bladet News Recommendation Dataset, `train` split, 18 to 25 May 2023): 15,143 users, 2,585,747 in-views and 233,763 clicks. Each user's observed 7-day rows are the control arm.
- Suppression δ = 0.15 removes each of a user's old-tier in-views independently, never the user's last in-view, and a removed in-view takes its click with it.
- Click lift τ = 0.025 turns each retained unclicked in-view into a click with a probability that scales the user's observed click rate by (1 + τ).
- The committed run uses both (scenario D). Its manifest, `data/manifests/case02.json`, records the raw-file md5 of each parquet file.

#### Active-user selection

- EB-NeRD retained only active users, those with 5 to 1,000 clicks over 18 May to 8 June 2023 and at least 5 in-view articles (Kruse et al. 2024, section 2.3.1).
- Every coverage and Type I error claim is therefore conditional on active readers selected on activity in and after the split week.
- Every logged user has at least one click in the 7 days (zero-click share 0.000), so in this harness E1 is clicks per resampled active reader, each of whom clicked at least once.

#### Old-article tier

- The old tier is the oldest tercile of the split's in-views by article age at impression (cut at 9.2 hours).
- EB-NeRD's article totals cover each article's first 7 days and overlap the split on 84.5% of in-views, so a totals-based tier would be built partly from the split's own clicks, a leakage of the kind Kaufman et al. (2012) describe.
- The old tier's share of in-views rises from 0.167 in the lightest activity decile to 0.385 in the heaviest, and the old tier clicks at 0.0444, which is 0.49 of E2.
- Validating article age against article click rate is uninformative (per-article Spearman −0.126 on 1,218 articles, one age tercile covered), since every article in the leakage-free subset is more than 168 hours old at impression against a cut of 9.2 hours. The tier rests on the mechanism alone.
- The contrast scenario rebuilds the tier from the split-contaminated totals and moves the E1 truth from −0.001% to −1.29% (row 5 in 0.5175 of replicates against 0.962), so the flat-engagement story is sensitive to the tier definition.

#### Negative-feedback guardrail

- EB-NeRD carries no "hide" or "not interested" action, so the guardrail is simulated in both arms (0.5% per in-view outside the old tier, three times that on old-tier in-views, with a Gamma(2, mean 1) multiplier per population user) and every guardrail figure is labelled simulated.
- At no true effect and 57,600 per arm, the guardrail verdict (Welch interval on negative-feedback actions per user) is pass at the +5% margin in 0.992 of 2,000 replicates (MC SE 0.0020) and at the +3% re-read margin in 0.7525 (MC SE 0.0096).
- A guardrail left unpowered for its margin is what a team stalls on or reads as a pass (Schultzberg, Ankargren and Frånberg 2024).

#### Licence

- The EB-NeRD general licence terms grant a research, non-commercial licence (clauses 1.1 and 4.2), allow publishing results that contain no exact parts of the dataset (4.2), forbid copying beyond the download (4.3), limit use to obtaining results from recommender systems (4.6) and forbid Ekstra Bladet marks in publications (4.8). This is a reading of the terms and gives no legal advice.
- The repository therefore commits aggregates only (the manifest, the operating-characteristic tables and the figures), and the data contract's column minima and maxima are the one place single-record values appear. `abf simulate case02` regenerates per-user frames from the reader's own download, and `abf simulate case02 --synthetic` runs the case without it on a calibrated parametric generator.

<details>
<summary><b>Order of decisions and seed selection: the rule and floor came first, the display seed was searched last</b></summary>

- The rule and its +0.5% floor were fixed first. The sample size was then re-sized from 64,100 to 57,600 per arm after the operating-characteristic check of scenario C, δ = 0.15 was kept for its row-5 rate, and the display seed was searched last.
- The committed seed, 20261002, equals the search start, so no seed was skipped. The story means the naive and delta-method tests both reject on E2, E1 lands in row 5, the guardrail verdict is pass and the assignment sample-ratio check raises no flag at alpha 0.001.
- The seed search found the story in 0.975 of 200 seeds (MC SE 1.1 points). A random seed shows it in 0.961 of 2,000 harness replicates (MC SE 0.0043), and scenario D finds E1 in row 5 in 0.962 of 2,000 (MC SE 0.0043).
- Scenario D is story-calibrated, so it measures how reliably the story appears in this harness and says nothing about how often such a story occurs in real experiments.

</details>

## What the data shows

Assignment and invariant checks raise no flag at alpha 0.001: control 57,381 and treatment 57,819 draws against 57,600 expected (chi-square 1.67, p = 0.197), with subscriber share, device mix and pre-period 21-day clicks per user also clean. The 19.1 million impressions and 1.78 million clicks of the committed run feed everything below.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/fig1_inviews_by_decile-dark.png">
  <img src="figures/fig1_inviews_by_decile.png" width="720" alt="In-views per eligible user, treatment minus control, fall by 5.29% overall (95% interval −6.60% to −3.97%), with the largest absolute gap in the heaviest activity decile (−39.7 in-views per user, interval −51.3 to −28.2).">
</picture>

*Figure 1. In-views per eligible user, treatment minus control, by pre-period activity decile with Welch intervals; committed draw, seed 20261002.*

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/fig2_one_estimate_four_intervals-dark.png">
  <img src="figures/fig2_one_estimate_four_intervals.png" width="720" alt="One E2 lift of +5.37% under four intervals: the delta-method, bootstrap and jackknife intervals agree (delta +4.93% to +5.81%) and are 1.49 times as wide as the dashboard interval (+5.07% to +5.66%).">
</picture>

*Figure 2. One estimate, four intervals; committed draw, seed 20261002.*

In Figure 2 the delta method and the jackknife agree because both are first-order linearisations of the same ratio, so their agreement checks the implementation and gives no independent confirmation.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/fig3_three_estimands-dark.png">
  <img src="figures/fig3_three_estimands.png" width="720" alt="Three estimands against the decision rule: click-through rate (+5.37%) and the mean user-level rate (+4.33%) rise, while clicks per user (−0.21%, interval −1.53% to +1.12%) stay flat against the +0.5% floor drawn on E1 only.">
</picture>

*Figure 3. Three estimands against the decision rule, with the +0.5% floor drawn on E1 only; committed draw, seed 20261002.*

| Estimand | Truth in scenario D | Selected illustrative draw, 95% interval |
|---|---:|---:|
| E2, click-through rate | +5.23% | +5.37% (+4.93% to +5.81%) |
| E3, mean user-level rate | +4.64% | +4.33% (+3.91% to +4.76%) |
| E1, clicks per user | −0.001% | −0.21% (−1.53% to +1.12%) |
| In-views per user | −4.97% | −5.29% (−6.60% to −3.97%) |
| Negative feedback per user (simulated) | −8.94% | −9.82% (−11.79% to −7.81%) |

Truths are finite-population means of expected potential outcomes, computed before any draw.

- Under a pure click lift (scenario C) all three estimands move by the same +2.5%, so they separate only when the denominator moves.
- Suppression alone (scenario B) raises click-through rate by 2.67% while clicks per user fall by 2.44%. Scenario D combines the two, so clicks per user are flat.
- No activity decile has a clicks-per-user interval that excludes zero, and the heaviest decile has the largest absolute loss (−0.82 clicks per user, interval −1.76 to +0.12).

## Operating characteristics

The harness runs B = 2,000 replicates per scenario at 57,600 draws per arm (scenario C at 52,500 per arm uses 105,000 draws, and the bootstrap rows use B = 500), oc seed 20261003. Every rate's Monte Carlo SE is in `results/case02/oc_scenarios.csv`.

| Scenario | δ | τ | What it establishes | Result |
|---|---:|---:|---|---|
| A | 0 | 0 | Calibration at no effect | Table below |
| B | 0.15 | 0 | Pure efficiency change | E1 upper bound below 0 (row 3) in 0.9545 of replicates (MC SE 0.0047) |
| C | 0 | 0.025 | Pure engagement gain | Full ship rule fires in 0.814 (MC SE 0.0087) |
| D | 0.15 | 0.025 | The committed run | E1 lands in row 5 in 0.962 (MC SE 0.0043) |
| C at 52,500 | 0 | 0.025 | Sizing on E1 alone | Full ship rule fires in 0.7575 (MC SE 0.0096) |
| D, leaked tier | 0.15 | 0.025 | Tier built on split-contaminated totals | E1 truth −1.29%; row 5 in 0.5175 and row 3 in 0.4825 (MC SE 0.0112 for both) |

Scenario A, rejection of a true null by estimator, with an acceptance band of 5% ± 1.96 MC SE. The band uses the MC SE of a true 5% rate (0.49 points at B = 2,000, so the upper edge is 5.955%), and the table prints the MC SE at the observed rate.

| Estimator | Rejection, % (MC SE) | Inside the band |
|---|---:|:---:|
| Naive E2 | 16.5 (0.83) | no |
| Delta-method E2 | 5.0 (0.49) | yes |
| Jackknife E2 | 5.0 (0.49) | yes |
| Bootstrap E2 (B = 500) | 4.6 (0.94) | yes |
| Welch E3 | 4.95 (0.49) | yes |
| Welch E1 | 5.95 (0.53) | yes |
| Delta-method E2 coverage | 95.0 (0.49) | n/a |

*Rates are percentages with the Monte Carlo SE in percentage points in parentheses. Proportions of replicates are printed as in `oc_scenarios.csv`, with the MC SE as a proportion.*

Every valid estimator rejects a true null within its acceptance band in scenario A, and the naive test rejects far outside it. Welch E1 sits at the edge of the band (119 rejections in 2,000).

<img src="figures/fig5_aa_intervals.gif" width="720" alt="Animation: A/A splits of the real readers drawn one at a time; the impression-level interval misses zero far more often than the user-level delta-method interval.">

*A/A splits of the real reader base drawn one at a time. The animation carries no rate, and the rates across 400 splits are under How the failure happens.*

<details>
<summary><b>Sizing: 57,600 draws per arm gives a full ship-rule rate of 0.814 against a target of 0.80 ± 0.025</b></summary>

- 57,600 resampled draws per arm was set so that the full ship rule (E1's lower bound above the +0.5% floor and the guardrail passing) fires with probability 0.80 under the simulated +2.5% gain.
- The analytic joint-rule sizing gave 64,100 per arm and predicted 0.800, assuming the E1 bound and the guardrail verdict are independent. The harness measured 0.8535 there, outside the pre-declared tolerance of 0.80 ± 0.025, because the guardrail's standard error was overstated by 1.41 in the sizing input.
- Interpolating between 52,500 (0.7575) and 64,100 (0.8535) pointed to about 57,635. 57,600 was run as the single candidate and measured 0.814 (MC SE 0.0087; 95% interval 0.796 to 0.831), inside the tolerance.
- That check and the full run's scenario C row share a seed. A second run at oc seed 20261011, not used before, measured 0.8215 (MC SE 0.0086), 0.4 MC SE inside the tolerance's upper limit of 0.825.
- The guardrail pass rate 0.992 times the E1 rate 0.822 gives 0.815 against the measured joint rate 0.814. The guardrail passes in 1,984 of 2,000 replicates, so the joint count lies between 1,644 + 1,984 − 2,000 = 1,628 and 1,644 whatever the dependence, and the agreement says little about independence. The measured count is 1,628, the lowest the range allows, since in all 16 replicates where the guardrail did not pass, E1 was above the floor.
- At a true lift of +1.0%, analytic power against the +0.5% floor is 0.110 at 57,600 per arm, so an inconclusive E1 is no evidence of no effect.
- The size table (B = 1,000) prints 0.754 at 52,500 and 0.858 at 64,100. The B = 2,000 confirmation run is tracked in `results/case02/oc_sizing_confirm.csv`, and the other B = 2,000 sizing runs are not in a tracked table.

</details>

### Sweeps

`abf oc case02 --sweeps` runs B = 1,000 replicates per point. The heterogeneity and tail sweeps use a parametric generator calibrated to the base at 57,600 draws per arm and are labelled simulated, while the size sweep resamples the real base. In every sweep except the depth-term-off point the naive test rejects far above its nominal 5% and the delta method stays near it.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/fig4_operating_characteristics-dark.png">
  <img src="figures/fig4_operating_characteristics.png" width="720" alt="Naive Type I error climbs with user heterogeneity (12.2% at σ = 0 to 74.7% at σ = 1.0) and with tail heaviness (29.0% at r = 0.25 down to 12.1% at r = 4), while delta E2 rejection stays between 3.9% and 5.3%; wall-clock time rises with sample size.">
</picture>

*Figure 4. Naive Type I error against heterogeneity and tail, and wall-clock time against sample size; scenario A, B = 1,000 replicates per point, oc seed 20261003.*

<details>
<summary><b>Heterogeneity and tail sweeps: the naive test rejects up to 74.7% of true nulls, the delta method stays between 3.9% and 5.3%</b></summary>

In the parametric generator the depth term ties a user's click probability, on the logit scale, to the centred log of that user's in-view count. Switching it off gives every user the same old-tier share of one third and the same click probability.

Naive Type I error against user heterogeneity (σ of the user-level propensity on the logit scale), scenario A:

| σ | Naive E2 rejection, % | Delta E2 rejection, % |
|---|---:|---:|
| 0 (depth term on) | 12.2 | 4.9 |
| 0.2 | 23.4 | 4.9 |
| 0.4 | 42.5 | 5.1 |
| 0.6 | 59.1 | 5.3 |
| 0.8 | 69.2 | 5.1 |
| 1.0 | 74.7 | 5.1 |
| 0 (depth term off) | 4.9 | 4.9 |

Naive Type I error against tail heaviness (negative-binomial dispersion r), scenario A:

| r | Naive E2 rejection, % | Delta E2 rejection, % |
|---|---:|---:|
| 0.25 | 29.0 | 3.9 |
| 0.5 | 20.5 | 4.8 |
| 1 | 15.5 | 4.5 |
| 2 | 13.4 | 4.3 |
| 4 | 12.1 | 4.7 |

*Every rate is a proportion of B = 1,000 replicates, so its Monte Carlo SE lies between 0.61 and 1.56 points.*

- The delta method sat within 3 MC SE of nominal in every evaluated scenario, conditional on the one generated population per sweep point. At σ = 0 with the depth term off the naive test also sits at nominal (4.9%), so the joint ablation removes the excess rejection in this run.
- At the heavy end the delta method's coverage is 96.1% at r = 0.25, and the 200-resample normal bootstrap's is 97.0% at r = 0.25 and 95.0% at r = 0.5 (MC SE 1.2 and 1.5 points). Undercoverage was expected there and none was observed. At B = 200 the MC SE at 95% coverage is 1.54 points, so a smaller shortfall would not be visible.

</details>

<details>
<summary><b>Size sweep and run times: the naive test stays between 15.4% and 18.5% at every size, and more users do not fix it</b></summary>

Size sweep on the real base by resampling, scenario A for the first three columns and scenario C for the last:

| Per arm | Naive E2 rejection, % | Delta E2 coverage, % | Bootstrap coverage, % (200 replicates) | Ship rate, scenario C |
|---:|---:|---:|---:|---:|
| 10,000 | 17.2 | 96.5 | 97.0 | 0.028 |
| 15,143 | 15.4 | 95.9 | 94.5 | 0.089 |
| 25,000 | 16.5 | 95.7 | 97.0 | 0.302 |
| 52,500 | 17.1 | 96.1 | 95.5 | 0.754 |
| 57,600 | 16.2 | 95.2 | 95.0 | 0.819 |
| 64,100 | 16.8 | 95.3 | 96.5 | 0.858 |
| 100,000 | 17.0 | 95.0 | 93.5 | 0.974 |
| 200,000 | 18.5 | 93.6 | 92.5 | 1.000 (all replicates) |

- The naive test's Type I error stays between 15.4% and 18.5% at every size (B = 1,000, MC SE 1.1 to 1.2 points), so more users narrow every interval while the naive interval stays miscalibrated.
- Delta-method coverage is 93.6% at 200,000 per arm (MC SE 0.77 points), a size that draws each of the 15,143 users about 13 times per arm, so it is a property of the resampling world and says nothing about real traffic.
- The 57,600 ship rate of 0.819 here (B = 1,000, MC SE 0.0122) uses the same oc seed as the core run's 0.814 (B = 2,000, MC SE 0.0087).
- Across the table the Monte Carlo SE is 0.58 to 0.77 points for delta-method coverage, 1.21 to 1.86 points for bootstrap coverage and at most 0.0145 for the ship rate.

Wall-clock time of one call, median of 3 replicates, at 57,600 and 200,000 resampled draws per arm (`results/case02/oc_sweep_runtime.csv`, column `median_seconds`):

| Method | 57,600 per arm | 200,000 per arm |
|---|---:|---:|
| Delta method | 0.0015 s | 0.0069 s |
| Jackknife | 0.0028 s | 0.0206 s |
| Bootstrap, normal, 200 resamples | 0.43 s | 2.03 s |
| Bootstrap, percentile, 1,000 resamples | 1.67 s | 9.27 s |

Disclosures on the sweeps:

- Each heterogeneity and tail sweep point is a single simulated population of 15,143 users, so the Monte Carlo SEs exclude between-population variance, and replicate seeds are shared across points.
- The bootstrap rows rest on 200 replicates and carry coarser Monte Carlo errors (1.54 points at 95%) than the delta method's cells (0.69 points at B = 1,000). The 1,000-resample percentile bootstrap is timed on 3 replicates and contributes to the wall-clock row only.
- The timings come from one Windows machine with two workers and do not transfer to other hardware.
- A rerun of `abf oc case02 --sweeps` in a fresh clone at commit d7ef8dc on 13 October 2026 reproduced `results/case02/oc_sweep_heterogeneity.csv`, `results/case02/oc_sweep_size.csv` and `results/case02/oc_sweep_tail.csv` byte for byte. The runtime table and `oc_sweep_meta.json` differed only in measured seconds, and `figures/fig4_operating_characteristics.png` was regenerated with different bytes.

</details>

## Decision blockers

An open blocker stops the decision under row 2 of the rule. Every unticked item below is read by row 2, and the ticked item is not.

- [ ] Assignment issue unresolved? None, since counts and invariants raise no flag at alpha 0.001
- [ ] Exposure measurement issue unresolved? None, with no logging failure, and the exposure unit being finer than the randomisation unit is a metric-construction issue
- [ ] Outcome logging issue unresolved? None, since final-day incompleteness is non-differential and handled by the analysis clock
- [ ] Missingness may be differential? No for measurement, since no column has a null and the 0 to 36 hour arrival delay is identical across arms. The treatment removes old-tier in-views and their clicks by design, which the data contract lists as treatment-induced event removal
- [ ] Guardrail breach or guardrail unmeasurable? No, since the guardrail is measured, in simulation, on every assigned user
- [ ] Duration insufficient for delayed outcomes? No, with a 7-day window and a 36-hour maximum delay
- [x] Metric denominator is a post-treatment quantity? Yes for E2 and E3, which blocks reading either as an engagement estimate. Row 2 does not read it, because the experiment can be decided on E1 (a caveat on the metric)

## Limits

> [!WARNING]
> The flat-engagement story is sensitive to the tier definition. Rebuilding the old tier from split-contaminated totals moves the E1 truth from −0.001% to −1.29%, and the real tier cannot be validated here (see Data provenance, old-article tier).

- Real guardrail signals are planned as later case sketches, and users are independent. A social feed carries interference risk through the feed itself, which is deferred to a later interference case.
- Item-level effects collapse into two article-age tiers, position effects ride on the old-article share, and there is no novelty effect within 7 days, with one device per user.
- Results are conditional on the active-reader selection, so the case says nothing about inactive or zero-click users. The target population is the active EB-NeRD readers of 18 to 25 May 2023 and the resampling world built on them.
- The committed run is one draw with a seed chosen by a stated rule (see the seed fold under Data provenance).
- The 15,143-user base is a small variant. A one-off check on 788,090 users of the large variant (400 A/A splits, 14 October 2026) gave a median delta-to-naive standard-error ratio of 1.46 (IQR 1.46 to 1.46) and a naive Type I error of 15.0% (60 of 400 splits, MC SE 1.8 points), so the ratio headline held. The old-tier mechanism check was not run on it and no other figure uses it (report: `case_studies/02_metric_that_told_two_stories/large_variant_check.md`).

## Reproduce

Run the demo with `uv run abf simulate case02 --synthetic`, which builds the tables on a calibrated parametric generator without the download and reproduces no number printed in this README.

To reproduce the published numbers, place the EB-NeRD small variant (RecSys Challenge 2024 release, after accepting its licence terms) under `data/raw/ebnerd_small`, then run:

```
uv run abf simulate case02
uv run python scripts/build_case02_notebook.py
uv run abf run case02
uv run abf oc case02
uv run abf oc case02 --sweeps
```

- `uv run python scripts/aa_splits_case02.py` rebuilds the 16.8% from the same dataset and writes `results/case02/aa_splits_small.json`. The clean-clone test below did not cover it.
- The builder `scripts/build_case02_notebook.py` writes `analysis.ipynb`, and `tests/unit/test_build_case02_notebook.py` fails if the committed notebook differs from what it writes. Case 01's notebook is the artefact itself and has no builder.
- `abf oc case02` and `abf oc case02 --sweeps` run in one uninterrupted pass and write to `results/case02/`. Unlike Case 01 they keep no unit cache, do not resume, and reject `--max-seconds`.

Expected runtime, from one run each on the author's machine:

- `abf run case02` took 20.79 s wall-clock on a cold cache (7 October 2026, CPython 3.14.0).
- `abf oc case02` took 1,483 s (24.7 minutes) at 57,600 per arm with two workers, against a 35-minute limit (`results/case02/oc_meta.json`, key `wall_clock_seconds`).
- `abf oc case02 --sweeps` took 2,464 s (41.1 minutes) with two workers, B = 1,000 and oc seed 20261003, against a 70-minute limit (`results/case02/oc_sweep_meta.json`, key `wall_clock_seconds`).

To check your run, note that on Windows 11 every tracked output matched the committed file byte for byte apart from listed timing and version fields, and the timing panel of the operating-characteristics figure is checked by eye. On Linux (WSL2) bytes differ but the numbers agree within floating-point noise (see the clean-clone fold), and the sweeps step was not reproduced there. The runtime table and `oc_sweep_meta.json` change on every rerun, and the raw data is not redistributed.

<details>
<summary><b>Clean-clone test: Windows 11 passes both verdicts, and WSL2 fails the byte test and passes the numerical-consistency test</b></summary>

On 2026-11-22 the five commands above ran from a fresh clone of commit d85b85a on Windows 11, and the first four ran from a fresh clone in WSL2 on the same machine. The first Windows attempt was aborted before any verdict when its window was closed, and the one permitted retry ran to completion. Each system was judged twice.

- Verdict 1 is the byte test registered on 2026-11-17: every tracked output equals the committed file byte for byte, apart from listed timing and version fields, the notebook's elapsed-time lines and the timing panel of the operating-characteristics figure (checked by eye).
- Verdict 2 is a numerical-consistency test added on 2026-11-21, after a pilot on 2026-11-19 had failed verdict 1 in WSL2. Decision fields (replicate estimates, rule rows, guardrail verdicts, sample sizes, coverage and rejection rates) must match exactly, and other floating-point values must agree within a relative 1e-9 on stated scales.

| System | Verdict 1 (registered 2026-11-17) | Verdict 2 (added 2026-11-21) |
|---|---|---|
| Windows 11 | PASS. The operating-characteristics figure changed in its timing panel only, checked by eye on 2026-11-22 | PASS, 0 rows failed, with the same figure check |
| WSL2 | FAIL under the criterion registered on 2026-11-17: 7 of 8 changed files fail | PASS, 0 rows failed, against the committed files and, for the two untracked tables, against the Windows clone |

What differs in WSL2:

- Figures 1 to 3 differ in bytes with 0 pixels changed, and two manifest keys differ (a relative lift in its last digits and the hash of the truth table, which verdict 2 recomputes).
- `oc_meta.json` records Python 3.14.4 where the committed one records 3.14.0.
- On both systems the locked environment installed numpy 2.5.5 and pandas 3.1.1, against the recorded 2.5.3 and 3.0.6, which verdict 1 allows as version fields.
- `oc_scenarios.csv` and `oc_truths.csv` differ by floating-point noise of at most a relative 1.22e-11 and 4.79e-15, which verdict 1 counts as failures.

The clean-clone clause of the condition for publishing this case is met as amended after the evidence. It is not a pass of the condition registered on 2026-11-17, because WSL2 fails verdict 1.

Limits of this test:

- It is a seeded replay with fixed replicate seeds, so it tests the two criteria and the pipeline's reproducibility and gives no test of the choice of criterion.
- No independent error budget is claimed for 1e-9, and verdict 2 does not detect a change smaller than 1e-9 on the unit scale for p-values and SRM p-values, or smaller than 1e-9 times the row scale for interval ends.
- A value that is exactly 0.0 on one system and a rounding residue on the other fails verdict 2 by design, as does a one-ULP difference in an exact field. In the pilot no 0.0 cell differed, and 0 of 73,000 estimate cells differed.
- The automated comparison of the memo's numbers with the tables is not exhaustive equivalence, and the origin of the floating-point differences is not localised.

</details>

## Sources

<details>
<summary><b>Six sources: estimator, bootstrap, leakage, population, guardrail power and licence</b></summary>

- Deng, Knoblich and Lu, Applying the Delta Method in Metric Analytics, KDD 2018 (the E2 estimator).
- Kruse et al., EB-NeRD: A Large-Scale Dataset for News Recommendation, RecSys Challenge 2024, arXiv 2410.03432 (the active-user selection, section 2.3.1).
- Schultzberg, Ankargren and Frånberg, Risk-aware product decisions in A/B tests with multiple metrics, arXiv 2402.11609, 2024 (the unpowered guardrail).
- Efron and Tibshirani, An Introduction to the Bootstrap, Chapman and Hall, 1993 (the bootstrap cross-check).
- Kaufman, Rosset, Perlich and Stitelman, Leakage in data mining, ACM TKDD 6(4), 2012 (the totals-based old tier).
- Ekstra Bladet, General License Terms for Use of Open Source Dataset, clauses 1.1, 4.2, 4.3, 4.6 and 4.8 (the licence reading).

</details>
