<p align="center">
<picture>
<source media="(max-width: 600px) and (prefers-color-scheme: dark)" srcset="../../.github/readme/dark/head-01-narrow.svg">
<source media="(max-width: 600px)" srcset="../../.github/readme/light/head-01-narrow.svg">
<source media="(prefers-color-scheme: dark)" srcset="../../.github/readme/dark/head-01.svg">
<img src="../../.github/readme/light/head-01.svg" width="100%" alt="Case 01: Lost Logs, Found Lift. Can you trust a lift after scan logs are lost? Decision: do not ship, stop the experiment.">
</picture>
</p>

Read the [decision memo](decision_memo.md), the [data contract](data_contract.md), the notebook [`analysis.ipynb`](analysis.ipynb) or the staged-rollout analysis [`rollout/README.md`](rollout/README.md).

> [!IMPORTANT]
> **Do not ship.** Stop the experiment, repair the redesigned station's scanner, check the repaired scan logging against the routing records, and rerun with the fix in place under a pre-declared design sized for an effect the production lead approves.
>
> - The team's dashboard comparison on day 14 showed a +6.4% relative lift in 7-day yield (95% interval +1.6% to +11.5%, p = 0.009), whose lower bound clears the +1.0% floor of the ship rule.
> - The redesigned station's scanner loses the scan for 35% of the new-station products from the older component batch (supply line A, batches 1 to 3), which the simulation sets to yield least. The routing-level sample-ratio check does not flag (chi-square 0.38), and the scan-level check does (chi-square 85.6).
> - The intent-to-treat (ITT) lift on the routed population is the valid estimate, +1.9% (interval −2.2% to +6.1%, p = 0.36), inside the rule's continue zone. The rule returns no decision while the scan and cycle-time blockers are open.

> [!NOTE]
> Simulated case; no real production event is involved. Single-run figures use seed 20260928, chosen by a stated rule to show this story, as 22.4% of random seeds do (MC SE 0.6 points). Rates come from 5,000 simulated replicates per scenario.

A redesigned assembly station is on a 50/50 product-randomised test planned for 21 days of intake. This interim look reads the 280,000 eligible products taken in during the first 14 days.

<details>
<summary><b>Reading key: the online experiment behind the story</b></summary>

| In this story | In an online experiment |
|---|---|
| product | user |
| old station / new station | legacy / redesigned checkout widget |
| scan | render (exposure) event |
| legacy manual route | server-rendered fallback, never exposed in either arm |
| older component batch | Android users on older app versions |
| finished product | completed order, so yield is conversion |
| packing-step error | payment-step error |
| cycle time | checkout latency |
| return | refund |

</details>

## How the failure happens

```mermaid
flowchart LR
  %% source: src/abforensics/simulation/assembly_incident.py (hash_assign L143, reached_scanner L462, logged_under L333-342); src/abforensics/inference/proportions.py L25; src/abforensics/diagnostics/srm.py L28
  A[Eligible products] --> B[Hash routing by arm]
  B --> G[ITT estimate, routed products]
  B --> C{Reaches the scanner?}
  C -- no, legacy route --> X[Outside the dashboard population]
  C -- yes --> E{Scan logged?}
  E -- lost, older batch, new station --> X
  E -- logged --> F[Dashboard population]
  F --> H[Triggered estimate on logged scans]
```

- About 15% of eligible products take the legacy manual route in both arms alike, independently of yield. They never reach the scanner and enter the ITT estimate only.
- The scan loss hits the older component batch, which yields at about half the rate of the rest (1.74% against 3.34% in the old-station arm of this run), so new-station products with a logged scan are enriched with better-yielding ones.
- On complete data the dashboard comparison is +5.5% with lower bound +0.96%, inside the continue zone, so the ship reading needs both the scan loss and the early day-14 read. The ITT estimate uses all routed products and is untouched by the loss.

## The experiment

| Unit | Definition |
|---|---|
| Randomisation unit | Product, by deterministic hash of product id at first eligibility |
| Eligibility unit | Product arriving at the assembly stage in the experiment window |
| Scan unit | Product for which the assembly station (old in the old-station arm, redesigned in the new-station arm) logged a scan |
| Outcome-observation unit | Product; finished within 7 days of first eligibility |
| Analysis unit | Product |
| Clustering unit | None assumed (one scanner per product; matching one product across scanners is an open risk) |

- The primary estimand is the ITT difference in expected 7-day yield among eligible products, E[Y(1) − Y(0)], absolute and as a relative lift over the old-station arm.
- The secondary estimand (the dashboard's) is the same difference among products that reach the scanner. The ITT effect is this effect diluted by the legacy-route products (+2.55% against +3.0% relative lift).
  - In this generator, assignment cannot change whether a product reaches the scanner, so with intact logging the triggered comparison is valid and more powerful against zero than ITT (scenario C below). In production the trigger must be checked separately to confirm it does not respond to the treatment.
  - Here the scan is lost differentially, so the logged-scan population targets neither estimand. Removing the older batch from both arms restores a valid triggered comparison on the triggered scale (about 76% of eligible products), and the exclusion is pre-specified because the batch is a pre-treatment attribute.
- The metric is 7-day yield per eligible product, counting finished products received by the analysis clock. The estimator is the difference in arm-level proportions with an unpooled Wald interval and a delta-method interval on the log ratio, exponentiated for the relative lift (`difference_in_proportions`), with two-sided pooled z-test p-values on the difference.
- The production lead supplies the +1.0% floor (the smallest relative lift that justifies the new station's maintenance cost) and the three guardrail margins.
- Timeline:
  - Intake runs for 21 days. The interim look reads days 1 to 14 (24 March, 12:00) and the final look all 21 days (31 March, 12:00), each once its outcomes are complete.
  - The final decision waits for the return guardrail, whose last cohort matures on 13 April, while the interim look reads returns on matured finished products only.

### Decision rule

The rule is checked in sequence at each look. It is pre-declared within the simulated experiment. In the build, its ordering, the guardrail verdict rule, the final-look boundary and the return guardrail's form were finalised after the committed run had been inspected. No verdict for this run changes under any version, and the operating characteristics evaluate the final rule.

1. Stop if any guardrail breaches.
2. No decision while a decision blocker is open (a scan or routing issue, a guardrail that cannot be measured, or, at the final look, a guardrail whose outcome window has not closed); investigate first.
3. Stop if the upper 95% bound on the relative ITT lift is below 0.
4. Ship if the lower bound on the relative ITT lift exceeds +1.0% (95% interval at the interim look, 97.5% at the final look, z = 2.24) and the must-pass guardrails pass.
5. Otherwise, at the interim look: continue to the final look.
6. Otherwise, at the final look: do not ship; the lift is not shown to exceed the +1.0% floor.

```mermaid
flowchart TD
  %% source: decision rule, numbered list above (rules 1 to 6)
  A{Any guardrail breached?} -- yes --> S[Stop]
  A -- no --> B{Decision blocker open?}
  B -- yes --> N[No decision, investigate]
  B -- no --> C{Upper bound below zero?}
  C -- yes --> S
  C -- no --> D{Bound above floor, guardrails pass?}
  D -- yes --> H[Ship]
  D -- "no, interim look" --> K[Continue to final look]
  D -- "no, final look" --> X[Do not ship]
```

- Each guardrail is tested against a non-inferiority margin on the new-station-minus-old-station difference (`config.yaml`). Packing-step errors (+0.3 points) and p95 cycle time (+5% relative) must both pass, and the return rate (+10% relative) is breach-only.
- A guardrail passes when the upper 95% bound is at or below its margin, breaches when the lower 95% bound is above it, and is inconclusive otherwise. At no true effect the packing-step guardrail passes about 95% of the time (analytic, normal approximation).
- A +10% return margin would pass a harmless change only about 18% of the time on a complete 14-day cohort (about 4,500 finished products per arm at a 5% return rate). Passing it 80% of the time would need about 33,000 per arm, so the return guardrail is breach-only. The +10% is the harm tolerance, since at the +1.0% ship floor a return increase above +18.8% would cancel the gain in kept finished products.

<details>
<summary><b>Design cost: at a true +1.0% lift the chance of shipping is 3.0% over both looks against 2.5% for one, and at the simulated +2.55% a clean rerun clears the bar about one time in seven</b></summary>

- At z = 1.96 for the interim look and z = 2.24 for the final look (correlation sqrt(14/21), information taken as proportional to products taken in), the probability of shipping at a true relative ITT lift of exactly +1.0% is 3.0% over both looks, against 2.5% for a single look and 3.85% if the final look reused z = 1.96.
- These are asymptotic primary-bound crossing probabilities and upper bounds, since the stop and guardrail conditions only remove ship outcomes. The simulation does not measure an error rate for the two-look policy.
- The two-sided analogue is 6.0% (7.7% with 1.96 at both of these unequal looks; Armitage, McPherson and Rowe, 1969, give 8.3% for two equally spaced looks).
- An O'Brien-Fleming boundary (z = 2.45 at day 14, 2.00 at day 21) would hold 2.5%, at the price of a stricter first look. Monitoring policy is the subject of a Phase 2 case.
- The design is sized for a 6% relative lift, the planning effect, which has 81% analytic power to reject zero at 140,000 products per arm. Against the ship rule's +1.0% margin the power is 65.5%, and 80% would need about 197,000 per arm. The design keeps 140,000 and states the 65.5%.
- The simulated truth is about half the planning effect, so an inconclusive ITT interval is expected. The ITT ship-rule rate at the interim look is 11.1% (Monte Carlo SE 0.4; analytic 11.1%), and a clean rerun would clear the bar at either look about one time in seven (14%, analytic, on the primary metric alone).
- Confirming +2.55% against the +1.0% floor with 80% probability would need about 2 million products per arm, roughly seven months of throughput. An inconclusive result is no evidence against the redesign, and the business question is whether a lift of this size is worth confirming at this throughput.

</details>

## What the data shows

Figures 1 to 3 and the numbers in this section come from the single committed run (seed 20260928).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/fig1_scan_gap_by_supply_line-dark.png">
  <img src="figures/fig1_scan_gap_by_supply_line.png" width="720" alt="The new-station-minus-old-station scan rate gap is confined to supply line A, batches 1 to 3, on the new-station side, at 30 to 31 points of those products (35% of the ones that reach the scanner). Every other cell is at parity, and both arms have about 15% of products with no scan.">
</picture>

*Figure 1. Scan rate gap by supply line and component batch, committed run (seed 20260928).*

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/fig2_older_batch_share-dark.png">
  <img src="figures/fig2_older_batch_share.png" width="720" alt="The older-batch share is balanced on the routed population (10.07% old station, 10.00% new station) and unbalanced on the population with a logged scan (10.07% against 6.69%).">
</picture>

*Figure 2. Share of products from the older component batch (supply line A, batches 1 to 3), a pre-treatment attribute, per arm, committed run (seed 20260928).*

The pre-period finished-product count on the logged-scan population shifts in the expected direction without being flagged (p = 0.28 against a 0.001 threshold). The excess lost products are 3.6% of the products the new station handles (3.0% of the arm) and average 0.36 pre-period finished products against 0.59, an expected shift of 0.008 against a standard error of 0.007. Composition invariants catch what outcome-proxy invariants miss at this magnitude.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/fig3_naive_vs_itt-dark.png">
  <img src="figures/fig3_naive_vs_itt.png" width="720" alt="The scan-based estimate is +5.5% at the data-complete date and +6.4% on the day-14 dashboard, against the +1.0% ship threshold; the gap to the ITT estimate is 3.6 points of relative lift in this run.">
</picture>

*Figure 3. Scan-based and ITT estimates on complete data against the +1.0% ship threshold, committed run (seed 20260928).*

<details>
<summary><b>The gap between the scan-based and ITT estimates is 3.6 points in this run and 2.18 points on average across scenario D</b></summary>

- The mean gap across scenario D replicates is 1.76 points of upward bias in the scan-based estimate against its own target, plus 0.45 points because the two estimators target different lifts (3.0% and 2.55%), less the ITT estimate's own +0.03 (SE 0.03) of Monte Carlo noise.
- Among the replicates that show the case's story the mean gap is 2.75 points and the mean ITT estimate 3.8% against a 2.55% truth, so this run's gap reflects how the seed was chosen as well as the bias.

</details>

### Result

| Population and clock | Relative lift | 95% interval | p | Zone of the interval against the +1.0% floor (ignoring blockers) |
|---|---:|---|---:|---|
| Logged scans, dashboard on day 14 | +6.4% | +1.6% to +11.5% | 0.009 | ship |
| Logged scans, complete data | +5.5% | +0.96% to +10.3% | 0.017 | continue |
| Logged scans, older component batch removed from both arms, complete data | +3.8% | −0.7% to +8.6% | 0.10 | not comparable (triggered scale) |
| Routed (ITT, the primary estimand), complete data | +1.9% | −2.2% to +6.1% | 0.36 | continue |

Blockers come before any reading of the estimate (rule 2), so the rule returns no decision at this look. Stopping is the analyst's step on top of the rule's output. Guardrails against the pre-declared margins:

- Packing-step errors per routed product (the randomisation unit) are 5.12% for new-station products and 5.16% for old-station products (difference −0.03 points (unrounded), interval −0.20 to +0.13, p = 0.70). The upper bound is below the +0.3-point margin, so the guardrail passes, and runs per product are equal by arm (1.30).
- The cycle time p95 ratio on measured runs is +0.3% (interval −0.2% to +0.8%) overall and +0.1% (−1.6% to +1.8%) within the older batch (product-clustered bootstrap, 2,000 resamples), both inside the +5% margin. The older batch is 6.6% of measured new-station runs against 10.1% of old-station runs, and its p95 is within about 1% of the rest, so the mix does not move the overall ratio.
- The timing event rides on the scan, so it is missing for 45% of older-batch new-station runs against 15% elsewhere. The simulated loss is random within the batch, so measured runs represent it, but the incident described (products moving off the station within the first second) would tie the loss to behaviour. The older-batch cycle time stays a blocker until the mechanism is verified.
- Returns can land up to 14 days after the finished product, so at the data-complete date (24 March) the window is open for 45% of finished products and the 4.63% counted so far is an understatement.
  - On matured finished products the rates are 5.04% in the new-station arm and 4.98% in the old-station arm (relative +1.4% (unrounded), interval −20.5% to +29.3%, p = 0.91). The lower bound is below the +10% margin, so there is no breach so far, and the interval spans the margin, which is why the guardrail is breach-only.
  - The interim cohorts complete on 6 April 2026, 12 and a half days after the rest of their data (this run's last finished product matures on 4 April), and the matured products come only from the first 8.4 days of intake. The final look's cohorts complete on 13 April, and the slowest guardrail sets the date of a complete decision.

### Recommendation

**Do not ship.**

1. Stop the experiment. This simulation generates days 1 to 14 of intake only, so it makes no claim about later intake.
2. Fix the scanner on the older component batch.
3. Check the repaired scan logging against the routing records by arm and batch. The production lead sets the acceptable loss in advance as a margin on the new-station-minus-old-station scan rate in every supply line and batch cell, because the scan-level SRM check misses a 10% loss 80.6% of the time. An A/A test of the pipeline is a further check and does not replace this one.
4. Rerun with the fix in place under a pre-declared design sized for an effect the production lead approves.

This run's ITT estimate is valid and inconclusive. It is not pooled with the rerun, because a restart after the fix does not form the contiguous final look the boundary assumes and the cycle-time guardrail for these cohorts cannot be recovered. The batch-excluded estimate is valid outside the older batch and does not answer the decision about all products. Before rerunning, the production lead should accept that a lift of the simulated size would clear the bar only about one time in seven.

The decision would change with scan parity after the fix, a lower ITT bound above +1.0% at the interim (95%) or final (97.5%) look, cycle time within its margin with a verified logging mechanism, and no return breach on the complete cohort.

## Operating characteristics

`abf oc case01` re-runs the generator with a fresh routing salt on every replicate and applies four estimators: the dashboard reading on day 14, logged scans on complete data, logged scans with the older batch removed from both arms, and ITT.

- Each is scored against its own target (the lift among products that reach the scanner for the scan-based estimators, the all-eligible lift for ITT) and against the ITT lift, the decision estimand. The batch-excluded relative truth coincides with +3.00% only because the simulated effect is a constant relative lift.
- B = 5,000 replicates per scenario and per loss-sweep point, 1,000 per yield-deficit point. Every rate carries its Monte Carlo SE, sqrt(r(1 − r)/B), and a Clopper-Pearson 95% interval where a rate is 0% or 100%, and every bias carries sd/sqrt(B). Tables are in `results/case01/oc_*.csv`, with run metadata in `oc_meta.json`.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="figures/fig4_operating_characteristics-dark.png">
  <img src="figures/fig4_operating_characteristics.png" width="720" alt="As the loss probability sweeps from 0.05 to 0.50, the day-14 dashboard reading's bias against its own target grows linearly from +0.26 to +2.53 points and its coverage falls from 95.0% to 83.1%; the batch-excluded estimator stays unbiased throughout.">
</picture>

*Figure 4. Operating characteristics against the loss probability (true lift 3%, B = 5,000 per point).*

The scenarios are A, a null with no incident; B, a null with the incident; C, a true effect with no incident; D, a true effect with the incident; and F, a true effect with scans lost in both arms. Ship-rule rate means the lower bound on the lift clears the +1.0% floor, with blockers and guardrails ignored. The Monte Carlo SE is in percentage points, in parentheses, for rates, and in points of relative lift for biases.

<details>
<summary><b>Full table: the day-14 dashboard reading is biased by +1.75 points in scenario D where ITT is +0.03</b></summary>

Bias and coverage

| Scenario, estimator | True lift | Bias, own target (points of relative lift) | Bias against ITT lift | Coverage, own target |
|---|---:|---:|---:|---:|
| A, dashboard, day 14 | +0.00% | +0.03 (0.03) | +0.03 (0.03) | 95.0% (0.3) |
| A, logged scans, complete data | +0.00% | +0.03 (0.03) | +0.03 (0.03) | 94.9% (0.3) |
| A, logged scans, older batch removed | +0.00% | +0.03 (0.03) | +0.03 (0.03) | 94.9% (0.3) |
| A, ITT | +0.00% | +0.03 (0.03) | +0.03 (0.03) | 94.9% (0.3) |
| B, dashboard, day 14 | +0.00% | +1.70 (0.03) | +1.70 (0.03) | 89.3% (0.4) |
| B, logged scans, complete data | +0.00% | +1.71 (0.03) | +1.71 (0.03) | 88.5% (0.5) |
| B, logged scans, older batch removed | +0.00% | +0.03 (0.03) | +0.03 (0.03) | 94.9% (0.3) |
| B, ITT | +0.00% | +0.03 (0.03) | +0.03 (0.03) | 94.9% (0.3) |
| C, dashboard, day 14 | +3.00% | +0.02 (0.03) | +0.47 (0.03) | 95.2% (0.3) |
| C, logged scans, complete data | +3.00% | +0.03 (0.03) | +0.48 (0.03) | 95.0% (0.3) |
| C, logged scans, older batch removed | +3.00% | +0.03 (0.03) | +0.48 (0.03) | 95.1% (0.3) |
| C, ITT | +2.55% | +0.03 (0.03) | +0.03 (0.03) | 94.7% (0.3) |
| D, dashboard, day 14 | +3.00% | +1.75 (0.03) | +2.20 (0.03) | 89.5% (0.4) |
| D, logged scans, complete data | +3.00% | +1.76 (0.03) | +2.21 (0.03) | 88.3% (0.5) |
| D, logged scans, older batch removed | +3.00% | +0.03 (0.03) | +0.48 (0.03) | 95.1% (0.3) |
| D, ITT | +2.55% | +0.03 (0.03) | +0.03 (0.03) | 94.7% (0.3) |
| F, dashboard, day 14 | +3.00% | +0.02 (0.03) | +0.47 (0.03) | 95.3% (0.3) |
| F, logged scans, complete data | +3.00% | +0.03 (0.03) | +0.48 (0.03) | 94.9% (0.3) |
| F, logged scans, older batch removed | +3.00% | +0.03 (0.03) | +0.48 (0.03) | 95.1% (0.3) |
| F, ITT | +2.55% | +0.03 (0.03) | +0.03 (0.03) | 94.7% (0.3) |

Rejection, ship-rule rate and scan-level SRM check

| Scenario, estimator | Rejects zero | Ship-rule rate (blockers and guardrails ignored) | Scan-level SRM flagged (alpha 0.001) |
|---|---:|---:|---:|
| A, dashboard, day 14 | 5.0% (0.3) | 0.96% (0.14) | 0.12% (0.05) |
| A, logged scans, complete data | 5.1% (0.3) | 1.1% (0.1) | 0.12% (0.05) |
| A, logged scans, older batch removed | 5.1% (0.3) | 1.0% (0.1) | 0.12% (0.05) |
| A, ITT | 5.1% (0.3) | 0.92% (0.14) | 0.12% (0.05) |
| B, dashboard, day 14 | 10.7% (0.4) | 4.5% (0.3) | 100% (CI ≥99.92%) |
| B, logged scans, complete data | 11.5% (0.5) | 5.0% (0.3) | 100% (CI ≥99.92%) |
| B, logged scans, older batch removed | 5.1% (0.3) | 1.0% (0.1) | 100% (CI ≥99.92%) |
| B, ITT | 5.1% (0.3) | 0.92% (0.14) | 100% (CI ≥99.92%) |
| C, dashboard, day 14 | 23.6% (0.6) | 12.7% (0.5) | 0.12% (0.05) |
| C, logged scans, complete data | 26.1% (0.6) | 14.0% (0.5) | 0.12% (0.05) |
| C, logged scans, older batch removed | 24.9% (0.6) | 13.4% (0.5) | 0.12% (0.05) |
| C, ITT | 23.2% (0.6) | 11.1% (0.4) | 0.12% (0.05) |
| D, dashboard, day 14 | 49.3% (0.7) | 33.0% (0.7) | 100% (CI ≥99.92%) |
| D, logged scans, complete data | 53.4% (0.7) | 36.0% (0.7) | 100% (CI ≥99.92%) |
| D, logged scans, older batch removed | 24.9% (0.6) | 13.4% (0.5) | 100% (CI ≥99.92%) |
| D, ITT | 23.2% (0.6) | 11.1% (0.4) | 100% (CI ≥99.92%) |
| F, dashboard, day 14 | 23.4% (0.6) | 12.4% (0.5) | 0.10% (0.04) |
| F, logged scans, complete data | 25.9% (0.6) | 13.7% (0.5) | 0.10% (0.04) |
| F, logged scans, older batch removed | 24.9% (0.6) | 13.4% (0.5) | 0.10% (0.04) |
| F, ITT | 23.2% (0.6) | 11.1% (0.4) | 0.10% (0.04) |

Rows share replicates by design (common random numbers). The batch-excluded rows are identical in A and B and in C, D and F, and so are the ITT rows, because the incident never touches those analyses. Differences between rows are read from paired contrasts.

</details>

<img src="figures/fig5_replicate_intervals.gif" width="720" alt="Animation: 95% intervals from simulated replicates of the incident accumulate one by one; the dashboard reading's intervals are shifted to the right of the true ITT lift while the ITT intervals centre on it.">

*Replicates of scenario D drawn one at a time. The animation carries no rate; the rates are below and in the full table.*

Across 5,000 replicates of the incident (scenario D), the day-14 dashboard reading's interval covers its own target 89.5% of the time (SE 0.4) and the decision-relevant ITT lift 85.8% (SE 0.5), against 94.7% (SE 0.3) for the ITT interval. Under a true null with the incident (scenario B) it reports a significant positive lift 10.2% of the time (SE 0.4), against 2.6% (SE 0.2) with no incident (scenario A), and rejects zero 10.7% of the time (SE 0.4) at a nominal 5%. The 85.8%, 10.2% and 2.6% come from `results/case01/oc_scenarios.csv`.

<details>
<summary><b>Paired contrasts: the incident alone raises the dashboard reading's ship-rule rate by 20.3 points over scenario C</b></summary>

The paired Monte Carlo SE is 47% to 81% of the unpaired SE for rates and far smaller for the bias contrast.

| Contrast | Difference | Paired MC SE |
|---|---:|---:|
| C: scan-based minus ITT, rejects zero (26.1% against 23.2%) | +2.9 percentage points | 0.4 |
| C: scan-based minus ITT, ship rule (14.0% against 11.1%) | +2.9 percentage points | 0.4 |
| C: scan-based (bound rescaled to the ITT lift) minus ITT, ship rule (12.3% against 11.1%) | +1.2 percentage points | 0.4 |
| B minus A: dashboard reading rejects zero (10.7% against 5.0%) | +5.7 percentage points | 0.4 |
| D minus C: dashboard reading ship rule (33.0% against 12.7%) | +20.3 percentage points | 0.6 |
| D minus C: dashboard reading coverage (89.5% against 95.2%) | −5.7 percentage points | 0.4 |
| D: dashboard reading on day 14 minus scan-based complete, ship rule (33.0% against 36.0%) | −3.1 percentage points (unrounded) | 0.4 |
| D: batch-excluded minus ITT, rejects zero (24.9% against 23.2%) | +1.7 percentage points | 0.5 |
| F minus C: scan-based bias (+0.028 against +0.030 points of relative lift) | −0.002 points | 0.005 |

</details>

What the scenarios say:

- Scenario C, effect with no incident. Triggered analysis is legitimate and more powerful, because with logging intact the scan-based estimator is unbiased for its own target. Part of its higher ship-rule rate is a change of scale, since the +1.0% margin is defined on the ITT lift and the triggered lift is larger by the dilution factor. Multiplying the triggered lower bound by the replicate's true dilution factor (0.850; an estimate from the old-station arm would differ by about 0.5% relative) leaves an excess of 1.2 points. That rescaling is an oracle, and the remaining 1.7 points come from applying an ITT margin to a triggered estimate.
- Scenario D, effect with the incident. The rise in the dashboard reading's ship-rule rate over C is caused entirely by the incident, because C and D analyse the same simulated experiments and differ only in which scans are logged. Removing the older batch from both arms removes the bias, leaving an estimator unbiased for its own target (bias +0.03 points, SE 0.03). The story the committed run shows (day-14 dashboard reading clears the ship rule, ITT continues, routing SRM does not flag) occurs in 22.4% of replicates (SE 0.6). ITT lands in the continue zone in 67.9% of the 1,648 replicates in which the dashboard reading clears the ship rule (MC SE 1.2).
- Scenario F, effect with loss in both arms. Scans are lost by the same mechanism at the same rate, and the scan-level SRM check flags 4.3% of replicates at alpha = 0.05 (SE 0.3), close to its nominal 5%. With a constant relative effect the estimate stays valid for the products whose scans survive, and the check has nothing to detect.
- Routing check. The routing-level SRM check flags 4.7% of replicates at alpha = 0.05 (SE 0.3), consistent with its nominal rate, and 0.06% at alpha = 0.001 (Clopper-Pearson interval 0.01% to 0.18%).

<details>
<summary><b>Loss sweep: a 10% scan loss, which the scan-level check misses 80.6% of the time, still moves the dashboard reading by 0.50 points</b></summary>

- Across the loss sweep in Figure 4, the dashboard reading's bias grows linearly (MC SE 0.04 or less), its coverage falls from 95.0% (SE 0.3) to 83.1% (SE 0.5), and the batch-excluded estimator stays unbiased throughout.
- The scan-level SRM check at alpha = 0.001 flags a 5% loss in 1.8% of replicates (SE 0.2), a 10% loss in 19.4% (SE 0.6) and a 15% loss in 65.5% (SE 0.7). It catches 95.2% of runs (SE 0.3) from a 20% loss and 99.8% (SE 0.1) from a 25% loss.
- The 10% loss, missed 80.6% of the time (SE 0.6), moves the reading by 0.50 points against its own target and 0.95 points against the ITT lift.
- Sweeping the older batch's yield deficit (`older_batch_logit_offset`, −0.6 to 0, B = 1,000 per point) moves the bias from +2.36 to +1.19 points (MC SE 0.08 or less). The bias persists at a zero offset because the batch yields less anyway (supply line A's own offset and fewer pre-period finished products).

</details>

## Decision blockers

Each ticked item blocks the decision, and decision rule 2 reads it as described.

- [ ] Routing issue unresolved. None; no flag at the stated threshold (chi-square 0.38).
- [x] Scan measurement issue unresolved. New-station scans are lost for the older batch, which blocks any reading of the dashboard comparison, and rule 2 reads it as a scan issue.
- [ ] Outcome logging issue unresolved. None, since the records delay is non-differential and the completion clock handles it.
- [x] Missingness may be differential. On scans only, so rule 2 reads it through the scan item.
- [x] Guardrail unmeasurable or not yet mature. Cycle time stays unverified under the loss mechanism, which blocks rule 4 and is read by rule 2 as a guardrail that cannot be measured. An open return window (6 April, or 13 April for the final look) blocks a decision at the final look only, so an interim ship would stay provisional.
- [ ] Duration insufficient for delayed outcomes. None is open once the completion clock is used.
- [x] Analysed population selected after routing. Yes for the dashboard reading (a logged scan is a post-routing event the new station changes), which is the scan issue rule 2 reads, and for the return guardrail (finished products), a metric caveat rule 2 does not read. No for the ITT metric, whose denominator is the routed population.

## Limits

The size of the dashboard reading's bias follows from data-generating constants, none of them sourced from a real production line. They include the older batch's yield deficit (logit offsets −0.30 for supply line A and −0.30 for batches 1 to 3, plus fewer pre-period finished products), its share of about 10% of products, the 35% scan loss and the 15% of products that never reach the scanner.

> [!WARNING]
> The loss is random within the older component batch. A loss that selected on behaviour (fast movers that yield less or more) would change the bias, and it is the cheapest assumption for a reader to challenge.

- The plant sees products reaching the scanner only as aggregate counts per supply line, batch and day, so a product-level re-triggering on those counts is unavailable.
- Other assumptions are one scanner per product, no interference between products, intact central records of finished products (the incident is scanner-side only), uniform hash-based routing, a 7-day window that captures the effect, and a new-station effect that is a constant relative lift among products that reach the scanner and zero for the rest.
- No covariate adjustment is used, although pre-period finished products predict yield. Variance reduction (CUPED) is a Phase 2 case.
- Open risks outside this simulation are cross-scanner identity, asymmetric filtering of test scans and novelty effects.
- The return comparison conditions on having been finished, a post-treatment event, which is harmless here only because the simulated effect on returns is zero.

## Reproduce

```
uv run abf simulate case01
uv run abf run case01
uv run abf oc case01
```

- `abf oc` caches each unit of work under `results/case01/parts/`, keyed by a hash of its inputs, the library versions and the source of the simulation and estimation modules. It resumes if interrupted, and `--max-seconds` splits a long run between units.
- All data is simulated by `abforensics.simulation.assembly_incident` (`abf simulate case01`). The seed, the true effect (+3.0% among products that reach the scanner; the ITT truth, +2.55%, is `expected_relative_lift_itt`), every incident parameter, row counts and content checksums are in `data/manifests/case01.json`, and the tables are described in [the data contract](data_contract.md).
- The incident is a plausible scan-log mechanism, and the narrative uses the present tense for readability. The notebook never reads the `truth` table, which is written for audit only.
- At commit 3908578, before the identifiers were renamed on 20 October, the three commands regenerated the then-committed manifest checksums and the five operating-characteristic tables in `results/case01/` byte for byte on Windows 11 (CPython 3.14.0) and on Linux (Ubuntu under WSL2, CPython 3.14.4). On both, the executed notebook printed the same results and wrote figures 1 to 3 pixel-identical to the committed ones.
- After the rename, the committed data and tables were regenerated with the locked library versions (NumPy 2.5.3, pandas 3.0.6, SciPy 1.18.1). `oc_meta.json` records that Windows 11 run (CPython 3.14.0), and the current manifest checksums reproduce from `config.yaml` on Linux as well.

<details>
<summary><b>The seed was chosen by a stated rule, so the committed run illustrates the mechanism and carries no rate</b></summary>

The rule is recorded in `config.yaml` and re-checked by `tests/simulation/test_case_seed.py`. It takes the first seed from 20260928 upwards whose single run shows the case's story (day-14 dashboard reading clears the ship rule, complete-data ITT interval in the continue zone, routing SRM check does not flag), and under the final generator 20260928, the first candidate, meets it. Because the seed was selected, every rate and bias claim comes from the operating characteristics above.

</details>

<details>
<summary><b>Names in the code and data: every term in the story maps to one identifier</b></summary>

| Term in this story | Identifier in the code and data |
|---|---|
| product | `product_id`, `products` table |
| old station / new station | `arm` = `control` / `treatment` |
| supply line A / B / C | `supply_line` = `A` / `B` / `C` |
| batch 1 to 6, untagged | `batch` = `1` to `6`, `untagged` |
| scan | `scans` table |
| reached the scanner | `truth.reached_scanner` |
| scan logged | `truth.scan_logged` |
| finished product | `finished_products` table |
| packing step | `packing_runs` table |
| the generator | `abforensics.simulation.assembly_incident` |

</details>

## Sources

<details>
<summary><b>Sources and code references</b></summary>

- Armitage, McPherson and Rowe, 1969, give the two-sided figure for two equally spaced looks quoted under design cost.
- The O'Brien-Fleming boundary is the alternative first-look boundary quoted under design cost.
- The mechanism diagram was checked against `src/abforensics/simulation/assembly_incident.py`, `src/abforensics/inference/proportions.py` and `src/abforensics/diagnostics/srm.py`.

</details>
