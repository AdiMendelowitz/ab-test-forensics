# Decision memo: assembly station redesign (experiment ASM-2026-03)

To: Production lead

From: Experimentation analyst

Date: 24 March 2026, the interim look

> [!IMPORTANT]
> **Do not ship.** Two gates come before any ship. First, stop the experiment, repair the scan instrumentation and check the repaired scan logging against the routing records by arm and batch. Then rerun under a pre-declared design sized for an effect you approve, because at the simulated lift this design would rarely clear the +1.0% floor.

Simulated case. Single-run figures use seed 20260928, chosen by a stated rule to show this pattern, as 22.4% of random seeds do (MC SE 0.6 points). Rates come from 5,000 simulated replicates. See the [README](README.md).

## The decision

Does the redesigned station raise 7-day yield enough to justify its maintenance cost?

- The pre-declared rule ships if the lower bound on the relative intent-to-treat (ITT) lift exceeds +1.0%, the packing-step and cycle-time guardrails pass, the return guardrail shows no breach and no blocker is open.
- The rule returns no decision for this run, and stopping is the analyst's step on top of it.
- Parts of the rule were finalised after this run was inspected, but no version changes its verdicts (README, Decision rule).

## What went wrong

The team's dashboard comparison on day 14 gave a +6.4% relative lift (interval +1.6% to +11.5%, p = 0.009), and its lower bound clears the +1.0% floor of the ship rule.

- It uses products with a logged scan, which split 114,707 new station to 119,182 old station (chi-square 85.6), while routing split 139,836 to 140,164.
- About 4,200 new-station products are missing in excess, all from the older component batch (supply line A, batches 1 to 3), where the simulated scanner loses 35% of scans.
- That batch yields at about half the rate of the rest (1.74% against 3.34% in the old-station arm), so the loss inflates the new-station rate.
- Across simulated replicates the day-14 dashboard reading overstates the ITT lift by 2.20 points on average (SE 0.03). Of that, 1.75 is bias from the loss and the rest is the dilution of the ITT effect.

## What the valid estimate says

The routed ITT relative lift is +1.9% (95% interval −2.2% to +6.1%, p = 0.36). With the scan and cycle-time blockers open, the rule gives no decision.

## Guardrails

- Packing-step errors pass the +0.3-point margin (5.12% new station, 5.16% old station).
- Cycle time is missing on 45% of older-batch new-station runs against 15% elsewhere, so it stays a blocker until the loss mechanism is verified.
- Returns are 5.0% in both arms on finished products whose window has closed, with no breach on the matured cohort so far. The window closes on 6 April. An open window blocks a decision at the final look only, so a ship at the interim look would stay provisional until its return cohorts complete.

At either look the rule first stops on a guardrail breach, gives no decision while a blocker is open and stops if the upper ITT bound is below zero. The table covers the reads that remain.

| Look | Lower ITT bound above +1.0%, guardrails pass, no blocker open | Otherwise |
|---|---|---|
| Interim | Ship, provisional until its return cohorts complete | Continue to the final look |
| Final | Ship once the return cohorts complete with no breach | Do not ship |

## Why the recommendation follows

In this generator, assignment cannot change whether a product reaches the scanner, so with intact logging the triggered comparison estimates the effect among products that reach it. In production that has to be checked separately, because the trigger itself must not respond to the treatment. Here logging differs by arm, so the dashboard population is no longer a random split.

A lift of the simulated size (+2.55% on all products) would clear the +1.0% floor only about one time in seven (14%, analytic) even on a clean rerun of this design. This run's ITT data stays valid but is not pooled with it.

## What would change the decision

- Scan parity after the fix, with the acceptable loss set in advance by you as a margin on the new-station-minus-old-station scan rate in every supply line and batch cell. The scan-level check misses a 10% loss 80.6% of the time, and an A/A test is a further check that does not replace this one.
- A lower ITT bound above +1.0% at the interim (95%) or final (97.5%) look.
- Cycle time within its +5% margin on the older batch, with a verified logging mechanism.
- No return breach on the complete cohort.

## Staged rollout

- After the repaired rerun passes, release through the three-stage ramp in [rollout/README.md](rollout/README.md).
- Read the ramp with the day-standardised contrast for the whole ramp, or with the final stage alone for the last allocation, and never pool the stages. In the simulation the baseline yield drifts upwards while the new-station share rises, so the pooled estimate averages +5.17% against a true relative effect of 2.55%. Its lower bound clears the +1.0% ship floor in 70.0% of rollouts, against 5.8% for the day-standardised contrast, and with no true effect it still clears the floor in 16.1%.
- A quiet stage-end check at the first stage is no evidence that the defect is gone. The ramp's scan-level sample-ratio check, run once at the end of each stage, flags the Case 01 defect 1.61% of the time at the first stage and 63.46% at the second, for this defect size.

## Open risk: records delay

The records delay is up to 36 hours and is generated identically in both arms, so any extract before 24 March 12:00 UTC is incomplete in both.
