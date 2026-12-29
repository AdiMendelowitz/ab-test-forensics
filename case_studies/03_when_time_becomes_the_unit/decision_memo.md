# Decision memo: demand-shifting incentive, hour-level dashboard and switchback epochs

For the operator's programme lead, from the experimentation analyst, dated 21 December 2026.

No real experiment ran. The load is real 2019 German demand, and the incentive and its rebound are simulated.

## Recommendation

Do not ship on this evidence and do not hold. The pre-declared rule, read on E-B at w = 4 for this cell, returns continue: −0.0116 (95% interval −0.0215 to −0.0016, log scale), with the upper limit above the floor F = −0.00501. The washout is set from the simulated carryover, which a real team would not know. The next step is the owner's choice: a longer run, shorter epochs or a different floor. The simulated sustained effect (−0.0101) lies below the floor, yet the ship branch fires in only 15.7% of draws (MC SE 0.8 points). Hold fires in 0.1% (MC SE 0.1 points) and continue in 84.3% (MC SE 0.8 points), B = 2,000.

## What the dashboard showed

The dashboard comparison treats every hour as an independent trial (estimator E-A) and gave −0.0138 (95% interval −0.0174 to −0.0103, log scale). On real 2019 load with no incentive, E-A rejected a true null on the unadjusted outcome in 53.0% of 2,000 draws at L = 24 and in 40.2% at L = 6, the epoch length of this run (MC SE 1.1 points each), against a nominal 5%.

## What the analysis found

- Epochs of L hours share one coin and the series is serially dependent, so the hour-level standard error is too small.
- A treated hour also leaves a trace, because part of the removed energy returns later. E-B at w = 0 has bias −0.00282 (log scale, MC SE 9.51e-05) against its own truth of −0.0100, and its coverage of 90.6% carries a flag. At w = 4 the bias is 1.01e-04 (MC SE 1.10e-04), 0.918 MC SE from zero.
- On the committed draw the w = 0 interval (−0.0224 to −0.00528) reads ship. In this cell the truth clears the floor, so the w = 0 ship rate of 44.4% (MC SE 1.1 points) is power.
- Where the rebound is full (delta = 5%, rho = 1) the effect is above the floor, and w = 0 ships in 56.7% of draws (MC SE 1.1 points) against 0.15% at w = 4 (MC SE 0.09 points).

## Why E-B at w = 4

The criteria were ordered on 2026-12-19, after the record run and the band scores: calibration, bias, coverage, width, power, branch rates. Across 2,000 draws E-B at w = 4:

- rejected a true null in 4.1% (MC SE 0.4 points);
- covered zero in 96.0% (MC SE 0.4 points);
- covered its own truth in 96.0% (MC SE 0.4 points);
- rejected tau_p = 0 in 49.8% (MC SE 1.1 points), using 1,458 epochs with 0.0% of draws excluded.

E-C and E-D (M = 2L) at w = 4 did not flag either and reject more often (50.7% and 53.3%). The rule stays on E-B because it is the pre-declared estimator.

## What would change the decision

The recommendation is withdrawn if a regenerated table (compared with exact keys, integers and labels, and floats within a relative tolerance of 2e-09) or a clean-clone run puts E-B at L = 6, k = 4, w = 4, adjusted outcome, more than 3.0 MC SE from 95% in coverage of its truth or of zero, or more than 3.0 MC SE from zero in bias.

## Staged rollout

Every figure in this memo comes from runs in which each epoch's coin is fair, so about half of all epochs are treated. A release that treats a different share, such as a small first stage, changes how often carryover from a treated epoch lands on another treated epoch, which moves the bias the washout has to absorb and the power. A fresh run at that share is needed before any figure here is relied on for it. Until then the rule's branch stays continue, and the next step is still the owner's choice set out in the Recommendation.

## Open risks

- Every rate is conditional on one year in one country.
- Carryover is simulated with a known order (k = 4), so no cell tests a longer one.
- The floor is a proposed threshold on an hour-weighted log average, which differs from the percentage reduction in total energy.
