# Decision memo: feed-ranking change, click-through rate and engagement

To: Feed product lead

From: Experimentation analyst

Date: 11 October 2026, revised 16 November 2026

> [!IMPORTANT]
> **Recommendation: do not ship the ranking change as an engagement gain.** The rule lands in row 5: clicks per eligible user changed from 15.43 to 15.40 (−0.21%, 95% interval −1.53% to +1.12%), so the gain is not shown to exceed the +0.5% floor. If the serving-cost case matters, decide it on its own efficiency rule.

No real experiment ran, and the README holds the detail of the simulation this memo reads.

## The decision

The new ranking had to raise engagement enough to justify its serving cost. The rule, fixed before the draw was selected, ships if:

- the lower bound of the 95% interval on relative lift in clicks per eligible user exceeds +0.5%, and
- the negative-feedback guardrail passes its +5% margin.

## What we found

- The team's dashboard reading was click-through rate up from 0.0904 to 0.0952 (5.37%), with a naive 95% interval of +5.07% to +5.66% and p far below 0.001.
- That comparison treats each impression as an independent trial, although sampled user draws were randomised. The user-level interval is 1.49 times as wide, and across 400 A/A splits of the real users the naive test rejects a true null at nominal 5% in 16.8% of splits (MC SE 1.9 points).
- The ranking change removes in-views that carried few clicks, so in-views per user fall by 5.29% (95% interval −6.60% to −3.97%) and the ratio rises.
- With a user-level interval, click-through rate is still up 5.37% (95% interval +4.93% to +5.81%), an impression-weighted statement. Clicks per eligible user, the quantity this decision reads, were not shown to rise, and the simulated guardrail passes (−9.82%, interval −11.79% to −7.81%).
- Assignment checks raise no flag at alpha 0.001 (control 57,381 and treatment 57,819 draws, p = 0.197).

## Why the recommendation follows

The lower bound on clicks per eligible user (−1.53%) sits below the +0.5% floor. Click-through rate and the mean user-level rate have a post-treatment denominator, so neither supports an engagement claim, a caveat that row 2 of the rule does not read.

## What would change the decision

An experiment sized for the question, with the lower bound on clicks per eligible user above +0.5% and the guardrail passing.

- 57,600 resampled draws per arm give 0.81 and 0.82 probability of that outcome (two runs of B = 2,000, MC SE 0.0087 and 0.0086) if the true gain is +2.5%. The harness gives no sizing for real traffic.
- An inconclusive result at that size is no evidence of no effect for a +1.0% gain, where analytic power against the floor is 0.110.

## Staged rollout

A staged release does not change which quantity this memo reads, clicks per eligible user, so the memo offers no stage reading.

## Open risks

- Every effect is simulated. Baselines resample 15,143 EB-NeRD readers, while treatment and the guardrail are simulated because the data records no negative feedback.
- The population is EB-NeRD active readers, treated as independent, so intervals are conditional on that selection and feed interference is not modelled.
- The memo reads one selected draw of a simulation built on EB-NeRD reading data (first seed at or above 20261002 showing the story), and a random seed shows it in 0.961 of 2,000 replicates (MC SE 0.0043).
