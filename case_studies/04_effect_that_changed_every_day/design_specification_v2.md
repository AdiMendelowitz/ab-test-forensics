# Case 04 design specification: The effect that changed every day
Repository: ab-test-forensics, `case_studies/04_effect_that_changed_every_day/` (CLI key `case04`, with the commands `abf simulate case04`, `abf oc case04` and `abf run case04`)
Version: v2, dated 2026-12-29. v1 was frozen on 2026-12-23, and its hashes and those of this file are in the repository's pre-registration file. v1 is published unchanged beside this file when the case is released. No operating-characteristic rate of this case is on record at the date of v2.
Status: the panel generator and the four estimators were built after v1 and are in the repository with their tests. The simulation harness, which produces every rate, is not built yet.
Reading notes: [Dn] is a derived figure in section 17. [Case 03, section n] is a section of the [Case 03 design specification](../03_when_time_becomes_the_unit/design_specification_v2.md). Figures marked "derived" are arithmetic done in this specification. An unpublished derivation script re-derived the t quantiles on 6 and 12 df, S, r1, r0, the analytic standard errors, the P5 ratio and the analytic covariance on 2026-12-23. The tests of section 14 pin further identities. Source statements that were not confirmed say so in section 15.

## What changed from v1

The estimands, estimators, decision rule, baseline values, seeds, predictions and scoring bands are those of v1. v1 left some settings open, and v2 fixes them before any rate is read, so that none can be chosen after seeing a result.

| Setting v1 left open | Fixed in v2 | Reason | Section |
|---|---|---|---|
| Effect sizes of the shape cells | 0.1, 0.2 and 0.4, every shape at every size (24 cells) | P5 and P6 already use 0.2, and half and double it show how each method changes with the size of the effect | 4 |
| Log-scale standard deviation of the heavy-tailed row | 1.0 for the user effect and the innovations | The tail is clearly skewed (skewness about 6.2), and one value keeps the probe to one setting | 5 |
| AR coefficients in the sensitivity cells | -0.3, 0, 0.3 and 0.7 | Negative, no, mild and strong day-to-day persistence around the baseline 0.52 | 5 |
| Weekly amplitude in the sensitivity cell | 1.0 | Double the baseline 0.5 | 5 |
| Arm-by-day shock variance | 0.001 and 0.004 | Small and moderate beside the daily contrast's own variance of 0.008 | 5 |
| How sensitivity values combine | One value changes at a time from the A/A baseline | A shift in a rate then traces to one setting | 5 |
| Replicates that run the randomisation test, B_D | 5,000 | One test takes a median of 0.065 s at 1,000 users, so the full count fits an overnight run | 4, 10 |
| Cache units | One cell is one unit, 44 in all | A stopped run resumes cell by cell | 10 |
| Time limit of the record run | 8 hours with 4 jobs | It fits overnight | 10 |

v2 also states four rules that v1 left unsaid:
- P4 is scored on seven named cells and is a hit only when all seven are inside the band (section 10).
- The Bonferroni rectangle uses normal quantiles for every estimator (section 4).
- In the heavy-tailed row the first day's noise is transformed like the innovations, and a value equal to a band end counts as inside, except at the strict bound of P6 (sections 5 and 10).
- The record run starts only after an independent code review of the harness leaves no serious fault open (section 10).

v2 departs from v1 in five places:
- Every committed table comes from the project owner's machine. v1 planned a CI run of the same commit that had to agree with it. v2 replaces that with a rerun of one named unit on the same machine, from a clean checkout, and drops the CI option for this case (sections 10 and 14). A rerun on one machine shows that the result repeats there. It does not show that another platform gives the same digits.
- The tests must pass on the project owner's machine and in the Windows CI job. The Linux CI jobs are read for information (section 14).
- The replicate floor for the randomisation test is 3,000 in P4, P5 and P6. v1 set 1,000 for P6 and no floor for the others.
- The harness reuses the seeding rule and the rate and mean summaries of Case 01 with the cache of Case 03, because the Case 01 functions `simulate_replicates` and `summarise` cannot take a daily panel (sections 10 and 11).
- The check of the README's numbers runs on the project owner's machine before the case is published (section 14).

The rest is wording. Internal labels, the review and approval history, and references to private files were removed or put in plain words. The timing projection of section 10 and the figure list of section 12 are still open, and neither can change a rate.

## 1. Executive summary

In the simulated scenario, a team runs a randomised experiment for 14 days, reads the chart of the daily lift and ships on its shape. Each day's effect is computed on the same
users, so the daily estimates are correlated across days. A regression of the daily effects on the day treats them as independent. In the source paper's real A/A data its intervals are
too narrow for the lift and too wide for the trend, and the joint region fails worst. The paper's lift is the day-0 intercept, whose OLS variance is dominated by the
slope term; its lift figures are not comparable to this case's window-mean b0. In this baseline OLS is anti-conservative on both parameters. The paper's opposite trend direction appears only in the sensitivity cell of
section 7. The shape of a correlated-noise chart is not evidence about the effect.

The case measures this on a simulated daily panel with a persistent user effect, autocorrelated daily noise and a weekly baseline cycle. Its product is one operating-characteristic
table: OLS on daily effects, a jackknife that deletes one user, a jackknife that deletes one bucket and a monotone-trend randomisation test, each scored against its own target and against
bands frozen before any run. The estimands are the lift b0, the trend b1 and a late-window lift (section 4).

The case teaches one thing: the variance of an estimate must respect the unit that was randomised, not the unit that was measured. Cases 02 and 03 are the other two instances of that
failure.

Relation to the literature. Haulk, Richardson and Soriano, "Testing for Trends in Online Experiments" (arXiv 2609.01973, 2026), give the daily-effect regression, the delete-one-unit jackknife
and the isotonic competitor. No code or data are released, so the generator here is built independently and adds a decaying novelty effect and a null with weekly seasonality,
which the paper does not test. Sadeghi et al. (arXiv 2102.12893) estimate user learning, the novelty and primacy effects, by difference-in-differences. This case is a reproducible
teaching benchmark and makes no methodological priority claim.

Two-minute version, first sketch: "The daily chart went up and to the right. On A/A data the same chart goes up and to the right 24% of the time under OLS. Resample the users, not the days." The 24% is the paper's OLS lift non-coverage and not a trend rejection rate (section 10, note on P2). A sentence that keeps "up and to the right" must quote a one-directional rate,
about half the two-sided rate of P2a.

## 2. Business decision

Decision: ship a change whose daily lift appears to be rising, or one that appears to fade.
Metric: the daily lift, on the absolute-difference scale, a positive lift being a benefit; PrePost is the percent-change reference.

Rule: a pre-declared late-window benefit threshold with its interval, never the shape alone, because a fading curve with positive late lift beats a rising curve that stays
negative. Let L8 be the mean lift over days 8 to 14 (section 4), F the benefit threshold and [lo, hi] the two-sided 95% interval of L8 from the user-level jackknife:
- ship when lo >= F;
- hold when hi < F;
- otherwise continue.
F = 0 on the absolute scale. The rule exists to separate a positive late lift from a negative one, so zero is its boundary. Case 01's +1.0% margin and Case 03's floor [Case 03, section 2] are on other metrics and scales and are not inherited, and the simulated outcome carries no cost or percent base that would set another value.
Reading a one-sided decision from a two-sided 95% interval follows Case 03 [Case 03, section 2]. The trend b1 is the diagnostic
that explains the shape and does not enter the rule. Rise and fade are two readings of the sign of b1; tests are two-sided and the multiplicity of rise and fade is
declared. This specification declares the b1 interval two-sided at 5% with no adjustment, because a two-sided 5% test on b1 is the declared rise-and-fade multiplicity and b1 does not
enter the rule.

Scope boundary: b0, b1 and L8 are estimands on the observed 14-day window and nothing is extrapolated. A trend is evidence about the long run and not a measurement of it, and the write-up
cites the long-term-effects literature.

## 3. Unit hierarchy

| Unit | Definition |
|---|---|
| Randomisation unit | The user: "user randomised, day measured" |
| Assignment mechanism | Complete randomisation at the user, n1 = n0 = n/2, fixed at day 1, sticky, with no re-entry or attrition |
| Variance-resampling unit | The user, and as a second form the bucket: a fixed hash of the user id, independent of assignment, used only as E-C's unit |
| Outcome-observation unit | The user-day: Y_it is the outcome of user i on day t |
| Analysis unit | Declared per estimator in section 4. The incident's analysis unit (OLS on daily effects) is the day |
| Window and clocks | 14 days, t = 1 to 14. Enrolment time and outcome-maturity time are different axes |
| Time index | Day since enrolment equals calendar day, because every user enrols on day 1; balanced panel, every assigned user observed on days 1 to 14 |
| Dependence structure | A persistent user effect, autocorrelated daily noise within a user, a weekly baseline cycle shared by all users. Arm-by-day shocks enter only in a robustness cell (section 7) |
| What is random | Users, their outcomes and the assignment, one child seed per replicate; the true daily-effect curve is fixed by the scenario |

All users enrol on day 1, so enrolment time and outcome-maturity time coincide. An earlier design decision had this case rest on the difference between the two, and this specification
departs from it. The reason: staggered enrolment unbalances the panel and voids the section 4 covariances. It is out of scope here.

E-D permutes whole user trajectories at the realised arm sizes. The bucket count is G = 50.

Notation: lift b0, trend b1, late-window lift L8, true daily effect delta_t with estimate d_t, user effect alpha_i, daily noise e_it, common day shock g_t, arm-by-day shock h_at.

## 4. Metric, estimand, estimator, decision rule

Notation. Days t = 1, ..., 14. The centred day index is c_t = t - 7.5, with values -6.5, -5.5, ..., 6.5, which sum to 0. delta_t is the true daily effect on day t, a fixed property of the
scenario's trend shape. a_i is the assignment of user i (1 treated, 0 control), n1 and n0 are the arm sizes, and d_t is the difference in arm means of Y_it on day t, on the absolute scale;
a percent change changes only d_t.

Definition of b0 and b1. For each shape, (b0, b1) is the least-squares linear projection of the true curve on the centred index:
(b0, b1) = argmin over (u, v) of sum_{t=1..14} ( delta_t - u - v c_t )^2.
The normal equations are sum_t (delta_t - b0 - b1 c_t) = 0 and sum_t c_t (delta_t - b0 - b1 c_t) = 0. Because sum_t c_t = 0 they decouple:
- b0 = (1/14) sum_t delta_t. So b0 on the centred index is the window mean of the true daily effects, whatever the shape.
- b1 = sum_t c_t delta_t / S with S = sum_t c_t^2 = 14 (14^2 - 1)/12 = 227.5 [D1].
Coverage of b1 therefore has a truth under every shape. For a linear curve delta_t = g + h c_t the projection returns b0 = g and b1 = h exactly.

Late-window estimand: L8 = (1/7) sum_{t=8..14} delta_t. Write delta_t = b0 + b1 c_t + r_t. By the normal equations r_t sums
to 0 over days 1 to 14 and is orthogonal to c_t. Then L8 = b0 + b1 mean_{8..14}(c_t) + mean_{8..14}(r_t), and mean_{8..14}(c_t) = (0.5 + 1.5 + ... + 6.5)/7 = 24.5/7 = 3.5 [D3]. So L8 = b0 +
3.5 b1 + rbar8, with rbar8 the mean residual over days 8 to 14. The identity L8 = b0 + 3.5 b1 holds exactly when delta_t is exactly linear on days 1 to 14, because then r_t = 0 for every t. It fails for the non-linear shapes, where rbar8 is generally non-zero. Worked by hand, a step curve (0 on days 1 to 7, 1 on days 8 to 14) gives b0 = 0.5, b1 = 7/65 = 0.10769, b0 + 3.5 b1
= 0.87692 and L8 = 1 [D4]. The late-window lift carries information that b0 and b1 do not under a changepoint, which is why it is used.

| Id | Estimand | Definition | Truth under a shape |
|---|---|---|---|
| b0 | Lift | window mean of delta_t, days 1 to 14, on the assigned population | (1/14) sum_t delta_t |
| b1 | Trend | slope of the least-squares projection of delta_t on c_t | sum_t c_t delta_t / 227.5 |
| L8 | Late-window lift | mean of delta_t over days 8 to 14 | (1/7) sum_{t=8..14} delta_t |
| (b0, b1) | Joint | the pair, reported as a joint region (below) | the pair of the shape |

How a staged release is read. A staged release widens exposure in stages and takes a read at the end of each stage. Each read has its own estimand, set by the days of exposure it
holds. For users exposed from day 1 and read at the end of day v, the read's estimand is the mean of delta_t over days 1 to v. A read restricted to days u to v has as its estimand the mean of
delta_t over days u to v. L8 is defined as the mean of delta_t over days 8 to 14, so:
- A stage that ends before day 8 holds no late-window day. Its read is an average of early days. It is not an estimate of L8, and the ship-or-hold rule is not applied to it.
- A stage that ends on day 8 to 13 holds part of the late window. Its estimand is the mean over the days held, which differs from L8 unless the curve makes the two equal.
- A read that holds all of days 8 to 14 estimates L8, and the rule of section 2 applies to that read.
Passing from an early read to L8 needs an assumed shape for delta_t. The identity L8 = b0 + 3.5 b1 holds for a curve that is exactly linear on days 1 to 14 and does not license a projection from a
shorter stage. Users added at a later stage have a day of exposure that differs from the calendar day. A read that pools them mixes exposure ages and has an estimand this case does not
define, because staggered enrolment is out of scope (section 3). No stage read is simulated and no stage-read number is given.

The assigned population is the users randomised, an intention-to-treat population. Shapes: linear, concave with p = 2 and p = 3, changepoint, decaying novelty effect and a null
with weekly seasonality, plus a constant-lift, zero-trend scenario, and a non-constant curve with b1 = 0 (P6).

Curve forms, with size s. The first three follow the paper's injected trends without its baseline-rate factor (read on 2026-12-22, section 15).

| Shape | delta_t | Source of the form |
|---|---|---|
| Linear | s (t - 1)/13 | the paper, p = 1 |
| Concave, p = 2 and p = 3 | s ((t - 1)/13)^(1/p) | the paper |
| Changepoint | s for t >= 8, else 0 | the paper (its day index starts at 0 and switches at 7) |
| Decaying novelty | s exp(-(t - 1)/3) | the rate 1/3 of Sadeghi et al.'s simulation |
| Null with weekly seasonality | 0, with the common weekly cycle of section 7 | this specification |
| Treatment by weekday (seasonal effect cell) | s sin(2 pi t/7) | this specification, [D13] |
| Constant lift (P5) | s | |
| Zero slope, non-monotone (P6) | A (c_t^2 - S/14), U-shaped, b0 = b1 = L8 = 0 | [D12] |

Effect sizes: s = 0.1, 0.2 and 0.4. The eight curves with a non-zero effect (linear, the two concave, changepoint, decaying novelty, treatment by weekday, constant lift and the U-shaped curve of P6) are each
crossed with the three sizes, which gives 24 cells. For the U-shaped curve s is the size from peak to trough, so A = s/42 [D12]. P5 and P6 are scored at s = 0.2 (section 10).

Estimators. Each estimator is scored for each estimand against that estimand's own truth and never pooled.

| Id | Estimator | Interval or test | Unit |
|---|---|---|---|
| E-A | OLS of d_t on (1, c_t) over 14 points, with its own standard errors | s^2/14 for b0, s^2/227.5 for b1, s^2 = RSS/12 [D9]; t12 critical value for b0 and b1 | day (the incident) |
| E-B | Same point estimates; delete-one-user jackknife | `jackknife_variance(frame, unit_col, statistic)`; normal critical value | user |
| E-C | Same point estimates; delete-one-bucket jackknife | `jackknife_variance` with the bucket as unit | bucket |
| E-D | Monotone-trend randomisation test | exact test of the sharp null, and exact for a constant lift (below); no estimand is estimated | user trajectory |

Critical values. E-A uses the t12 0.975 quantile 2.1788 for b0 and b1; its joint region uses q = 2 F0.95(2,12) = 7.7706, closed form 12 (0.05^(-1/6) - 1) [D10]. E-B uses the normal 1.959964 (Case 03 convention [Case 03, section 4]). E-C uses t on G - 1 df, and q = 2(G-1)/(G-2) F0.95(2, G-2) for its joint region, with G = 50. E-A for L8: point estimate mean(d_8..d_14); the interval treats the 7 days as independent, variance s8^2/7, s8^2 the sample variance of d_8..d_14 on 6
df, critical value t6 = 2.4469 [D10].

E-A, E-B and E-C share their point estimates and differ only in the interval. E-D permutes treatment labels across whole user trajectories. Its statistic is the
order-restricted statistic of Bartholomew (1959) as the paper uses it, computed on within-user-centred outcomes: with d'_t the daily contrast of Y_it - ybar_i, fit d' by pool-adjacent-violators
under a non-decreasing order, giving m_up, and take T_up = sum_t d'_t^2 - sum_t (d'_t - m_up_t)^2. T_down is the same under a non-increasing order, and T = max(T_up, T_down). The paper's test is
one-sided for an increase and takes its critical value from a cluster bootstrap. Here the test is two-sided through the maximum and is calibrated by randomisation.

Reduction to a difference in means (balanced panel, absolute scale). With y_i = (1/14) sum_t Y_it, z_i = sum_t c_t Y_it / 227.5 and w_i = (1/7) sum_{t=8..14} Y_it, b0_hat = ybar_1 - ybar_0,
b1_hat = zbar_1 - zbar_0 and L8_hat = wbar_1 - wbar_0, because each is a fixed linear combination of the daily arm-mean differences. The user-level jackknife of each is therefore the
delete-one-user jackknife of a two-sample difference in means, and the identity of Case 03's P1 applies: with n1 = n0 = n/2 the jackknife variance equals the Welch variance times (n - 1)/(n -
2) [Case 03, sections 10 and 17]. On a percent-change scale the reduction fails and the jackknife acts on arm totals.

Why OLS misstates the variance, under the section 7 baseline generator (derived). Let K = 1/n1 + 1/n0, sigma_u^2 the variance of alpha_i, sigma_e^2 the marginal variance of e_it and phi its
lag-one coefficient; the config fixes the marginal variance of e_it. The weekly cycle and the effect are the same function of t for every user in an arm, so they drop
out of the covariance. Users and arms are independent, so Cov(d_s, d_t) = K (sigma_u^2 + sigma_e^2 phi^|s - t|). With Phi_st = phi^|s - t| and 1 the vector of ones:
- Var(b0_hat) = K (sigma_u^2 + sigma_e^2 1'Phi 1 / 196).
- Var(b1_hat) = K sigma_e^2 c'Phi c / 227.5^2, with no sigma_u^2 term because sum_t c_t = 0.
- Cov(b0_hat, b1_hat) = K sigma_e^2 (1/(14 x 227.5)) sum_t c_t r_t with r_t = sum_s phi^|s - t|. The map t -> 15 - t sends c_t to -c_t and leaves |s - t| unchanged, so r_t = r_(15 - t) and the
  sum is 0 [D8].
- OLS reads s^2 = RSS/12 with E[RSS] = tr((I - H) C) + delta'(I - H) delta, H the hat matrix of the columns (1, c) and C the covariance matrix above. Since (I - H) 1 = 0, the sigma_u^2 part
  of C drops out of RSS. OLS never sees the persistent user effect, so its expected lift variance has no sigma_u^2 term and the true one has it. Its direction on the trend variance depends on
  phi and on the misfit term. Under A/A the misfit term is zero and the OLS trend t-statistic depends on phi alone. OLS understates the trend variance for phi > 0 (true over expected-OLS
  variance ratio 1.80 at phi = 0.3, 2.87 at 0.5) and overstates it for phi < 0 (0.58 at phi = -0.3) [D11]. The paper's pattern is a lift interval that is too narrow and a trend interval that is too wide. In the baseline this needs phi < 0. A user-specific weekday effect also produces it
  at phi >= 0 (component ratio 0.51, and 0.68 in the sensitivity cell at phi = 0) [D16].

Which noise each interval can capture.

| Noise source | Effect on the daily contrasts | E-A (OLS) | E-B, E-C (jackknife) | E-D (randomisation) |
|---|---|---|---|---|
| Persistent user effect alpha_i | the same shift on all 14 days: moves b0 and L8, never b1 | cannot capture it | captures it | holds it fixed by centring within user |
| Serial noise e_it within a user | correlated daily errors | treats days as independent, so misstates it | captures it | captures it |
| Common calendar shock g_t, weekly cycle s_t | cancels exactly in every d_t | nothing to capture | nothing to capture | nothing to capture |
| Arm-by-day shock h_at | adds h_1t - h_0t to d_t, and does not shrink with more users | captures it if independent across days, as part of the residual scatter | cannot capture it: deleting users or buckets leaves h_at in place [D15] | cannot capture it: relabelling users does not redraw h_at |

Joint region. For theta = (b0, b1) with estimate theta_hat and jackknife covariance V_hat, R = { theta : (theta_hat - theta)' V_hat^(-1) (theta_hat - theta) <= q }, with q the 0.95 quantile of
a chi-square on 2 degrees of freedom, q = -2 ln 0.05 = 5.9915 [D6]. Joint coverage is the share of replicates whose shape truth (b0, b1) lies in R. The jackknife variance is a
quadratic form in the leave-one-out statistics, so Cov_jk(b0, b1) = (V_jk(b0 + b1) - V_jk(b0) - V_jk(b1))/2, which needs only `jackknife_variance` on three scalar statistics. OLS uses
its own diagonal V_hat [D9]. The ellipse is the primary joint region. The Bonferroni rectangle on the Case 03 pattern [Case 03, section 4] is reported beside it, not predicted,
with normal quantiles for all three estimators. E-C uses q = 2(G-1)/(G-2) F0.95(2, G-2) in place of the chi-square value.


Nulls, direction and calibration, stated before any simulation. Three different statements are kept apart: no effect on any day, the same effect on every day, and zero linear slope. A
U-shaped curve has zero slope without being constant.

| Test | Null | Direction | Calibration | What it does not answer |
|---|---|---|---|---|
| E-A on b0, b1, L8 | the named parameter is 0 | two-sided, 5% | t12 for b0 and b1, t6 for L8, under an independent-days assumption that section 7 breaks | anything about constancy |
| E-B, E-C on b0, b1, L8 | the named parameter is 0 | two-sided, 5% | normal for E-B, t on G - 1 df for E-C, user-level noise only | constancy, and arm-by-day shocks |
| E-D | an additive effect constant in t for every user (this includes the sharp null delta_t = 0) | monotone rise or monotone fall, two-sided through T | randomisation distribution, R relabellings | it is not a test of b1 = 0 |

- Sharp null: delta_t = 0 on every day, so Y_it(1) = Y_it(0). Observed outcomes are then fixed under relabelling and the permutation distribution of any statistic is exact. With R relabellings
  of whole trajectories, p = (1 + #{T* >= T_obs})/(1 + R), and P(p <= 0.05) <= 0.05, the Case 03 form [Case 03, section 4].
  R = 999, so that 0.05 (R + 1) = 50 is an integer. E-D runs on B_D = 5,000 replicates in every E-D cell.
- Constant non-zero lift: not the sharp null. E-D's statistic is a function of Y_it - ybar_i only, so a constant additive lift leaves its inputs unchanged and E-D is exact for an additive effect constant in t for every user, as well as for the sharp null. This holds under the baseline generator. It does not hold with arm-by-day shocks.
- Zero slope: b1 = 0. It contains the sharp null, every constant lift and every non-constant curve orthogonal to c_t. E-D is not a test of it, because a non-constant curve with b1 = 0 can be
  rejected. The no-trend question is answered by the b1 interval of E-B.

## 5. Experiment design

- Users: n = 1,000 (500 per arm) in the baseline. No source fixes the count. It is fixed, with no stability rule (section 10).
- User-count sweep, which finds the count below which the jackknife becomes unstable: n = 20, 50, 100, 200, 500 and 1,000. The sweep scores E-B only, because a hash into G = 50 buckets leaves buckets empty below about n = 200 (expected 33.4 empty at n = 20, 0.88 at n = 200), and E-C is reported at n >= 500.
  Criterion: the threshold is the smallest sweep point from which upward the A/A coverage of b0, b1, L8 and the joint region all lie inside 93 to 97% at B = 5,000.
  Analytically, under the Gaussian baseline with equal arms, marginal jackknife coverage stays inside the band down to about n = 20 (about 94.1%). Only the chi-square ellipse fails at small n (about
  92.3% at n = 20, which is outside the band, and 94.0% at n = 50, which is inside it) [D17]. On the Gaussian baseline the sweep therefore measures a critical-value choice.
- Heavy-tailed sweep row, pre-declared, the instability probe: the same sweep points with a lognormal user effect alpha_i and lognormal innovations nu_it, each centred and scaled to its baseline variance, reported and not predicted. A heavy tail on alpha_i alone would leave b1 untouched, because sum_t c_t = 0 removes alpha_i from the slope.
  The log-scale standard deviation is 1.0 for both. The first day's noise e_i1 takes the same transform at its marginal variance.
- Grid: the A/A baseline and the 24 effect cells of section 4. Sensitivity cells, each the A/A baseline with one value changed: phi = -0.3, 0, 0.3 and 0.7; weekly amplitude 1.0; and the user-by-weekday effect (section 7).
  Robustness cells: arm-by-day shocks with sigma_h^2 = 0.001 and 0.004 (section 7). Effect size is crossed only with the shapes. Every cell other than the frozen baseline is
  sensitivity and no cell is chosen after the fact.
- Replicates: B = 5,000 per cell, and B_D = 5,000 for E-D.
- Seeds: random 32-bit draws made at the freeze, not chosen by outcome [Case 03, section 5] (case seed 4112286184 and OC seed 805709341, drawn on 2026-12-23); one child seed per
  replicate.
- Displayed run: the baseline cell on the case seed, with no selection by outcome, which is the seed-selection rule [Case 03, section 5].
- Power is stated against the decision margin. The case is about validity and the user count is not sized for power. Under the baseline generator the analytic standard
  error of L8_hat is the square root of K (sigma_u^2 + sigma_e^2 w'Phi w), with w equal to 1/7 on days 8 to 14 and 0 elsewhere, and the approximate probability of "ship" at a true late lift L8 is
  the standard normal distribution function at (L8 - F)/SE - 1.959964. Section 10 gives the standard error, and the measured ship rate is reported per cell.

## 6. Data provenance and simulation disclosure

All data in this case are simulated. The source paper's simulations rest on YouTube A/A data and no code or data are released. No real data are used: the generator is new,
and a clean clone runs with no download. README disclosure, first screen: the panel, the effect and the incident are simulated, and no team ran this experiment. No sentence
describes the simulated incident as real. Manifest contents follow the Case 01 pattern; the meta fields are seed, B, scenario ids, code SHA-256 and library versions [Case 03, section 10].

## 7. Incident mechanism

Generator for one user-day (this notation is this specification's): Y_it = alpha_i + s_t + a_i delta_t + e_it, with alpha_i independent across users with
variance sigma_u^2, s_t a weekly cycle of period 7 shared by all users, and e_it = phi e_i,t-1 + nu_it a stationary AR(1) within user (alpha_i and nu_it Gaussian, e_i1
drawn from the stationary law of the AR(1), variances marginal). Here s_t = A sin(2 pi t/7), A the weekly amplitude. The phase has no effect on the baseline, because s_t cancels.
Because s_t and delta_t are common to an arm, the covariance formulas of section 4 hold. The generator is new code. Section 11 names what the harness reuses.

Noise sources, kept as separate scenarios.

| Scenario | Added to Y_it | Status |
|---|---|---|
| Baseline | alpha_i + e_it (user-level, serial) and the weekly cycle s_t | frozen baseline cell |
| Common day shock | g_t, the same for both arms | cancels in every d_t: a deterministic test (section 14), not a simulated cell |
| Arm-by-day shock | h_at, independent N(0, sigma_h^2) over arms and days, shared by every user of arm a on day t | robustness cell, never the baseline |

In the arm-by-day cell Cov(d_s, d_t) gains 2 sigma_h^2 on the diagonal (s = t). The truth of each estimand stays that of delta_t, and each replicate draws new shocks, so the score averages over
new calendars. A score conditional on one realised set of shocks would carry h_1t - h_0t inside the daily effect and could not separate the two. Expected direction, reported and not predicted: the
E-B and E-C intervals are too narrow and E-D rejects more than nominal, because neither redraws h_at (section 4).

Weekly cycle on the absolute scale. An additive s_t common to all users cancels from every estimator and truth. It stays in the baseline, where the A/A row shows that
it cancels. That is the null with weekly seasonality. The seasonal effect is a separate cell, treatment by weekday, delta_t = s sin(2 pi t/7): it has b0 = L8 = 0 and
b1 = s sum_t c_t sin(2 pi t/7)/227.5, which is not zero [D11, D13]. That truth goes in the manifest and the cell is scored as an effect cell, not a null.

Sensitivity cell, pre-declared: "user-by-weekday effect, tau^2 = 2 sigma_e^2, phi = 0, reported not predicted". On A/A data, add to Y_it a random effect of user i and weekday (t mod 7),
independent across users, with variance tau^2. It adds K tau^2 to Cov(d_s, d_t) when s ≡ t (mod 7) and nothing otherwise. The other values are those of the baseline.

The simulated incident: the experiment randomised users and the team read the daily chart through E-A. Consequences, each measured in section 10: (1) OLS standard errors ignore the persistent
user effect, so the lift interval is too narrow (section 4); (2) the trend interval is wrong in a direction that depends on the correlation; (3) the joint-region failure is reported, not predicted from the paper; (4) a chart that rises or falls through correlated noise is read as a trend. The A/A calibration is the first row.

Source-paper reference, 1,000 real 14-day A/A experiments without covariates: OLS lift coverage 76%, trend coverage 99%, joint 55%; jackknife about 95% on each. These are the
paper's measurements and not predictions for this generator. The paper's lift is the day-0 intercept, whose OLS variance is dominated by the slope term; its lift figures are not comparable to this case's window-mean b0.

## 8. Diagnostic workflow (the notebook's spine)

1. State the design: users, arms, window, buckets, generator parameters; check the realised split against the planned one ("did not flag" or "flagged").
2. Plot the daily lift d_t with the OLS line and band, as the team saw it; run E-A for b0, b1 and L8.
3. Re-analyse at the randomised unit: E-B by user, E-C by bucket. Point estimates do not move; intervals do.
4. Run the sharp-null test E-D and state what it does and does not test; show the constant-lift, zero-trend cell with E-D and E-B side by side, and the U-shaped cell beside it.
5. Read the decision rule on L8 and state what b0 and b1 add.

## 9. Decision blockers

- The analysis unit differs from the randomisation unit (E-A): blocks any reading of the OLS interval.
- The curve is not linear: b1 is a projection and L8 differs from b0 + 3.5 b1 (section 4); blocks reading b1 as the slope of a changepoint or concave curve.
- The sharp-null test is read as a no-trend test: blocks any no-trend claim from E-D.
- The user count is below the jackknife's instability threshold: blocks any jackknife interval at that size.
- Arm-specific day shocks are suspected (for example a fault that hits one arm on one day): blocks reading the jackknife interval or the E-D p-value as covering them.
- A stage read that holds no late-window day, or only part of the late window, is read as L8: blocks the ship-or-hold rule on that read.
- Extrapolation beyond day 14 is out of scope.

## 10. Operating-characteristic validation

B = 5,000 replicates per cell, Monte Carlo standard error sqrt(0.05 x 0.95/5,000) = 0.31 points at 5% and at 95% [D5], reported beside every rate; every bias carries its own MC SE. Harness: new code that reuses the seeding rule and summaries of Case 01 and the per-unit cache and meta JSON of Case 03 (section 11). Meta fields: seed, B, scenario ids, code SHA-256 and library versions
[Case 03, section 10]. One cell is one cache unit.

| Units | Count | Estimators |
|---|---|---|
| A/A baseline | 1 | all four |
| Effect cells: eight curves at three sizes | 24 | all four |
| phi = -0.3, 0, 0.3, 0.7 | 4 | all four |
| Weekly amplitude 1.0 | 1 | all four |
| Arm-by-day shocks, sigma_h^2 = 0.001, 0.004 | 2 | all four |
| User-by-weekday effect | 1 | all four |
| User-count sweep, n = 20, 50, 100, 200, 500 | 5 | E-B, and E-C at 500 |
| Heavy-tailed sweep, n = 20 to 1,000 | 6 | E-B, and E-C at 500 and 1,000 |

That is 44 units, of which 33 run E-D. The sweep's n = 1,000 point is the A/A baseline.

Order of work. (1) Truths per (shape, parameters) for b0, b1 and L8 from the formulas of section 4, written to the manifest before any replicate runs. (2) The A/A row first, every
estimator, with the empirical 14 by 14 covariance of the daily contrasts d_t across replicates beside the analytic K (sigma_u^2 + sigma_e^2 phi^|s - t|). (3) Effect cells: coverage of b0,
b1, L8 and the joint region, power per shape, and the three null-contrast cells: zero effect (the A/A row), non-zero flat (P5) and zero slope, non-monotone (P6). (4) The arm-by-day robustness
cell. (5) The user-count sweep for the jackknife's instability threshold, with its heavy-tailed row. (6) The sensitivity cell "user-by-weekday effect, tau^2 = 2 sigma_e^2, phi = 0, reported not
predicted" (section 7).

What each score conditions on. Every replicate draws new users, noise and assignment, and the delta_t curve is fixed. The weekly cycle is one fixed calendar, and it cancels, so conditioning on it
and averaging over it give the same score. Common day shocks cancel in the same way. Arm-by-day shocks are redrawn every replicate, so that cell averages over new calendars (section 7). Every score
of the frozen baseline is therefore free of the choice.

Frozen baseline scenario; one scenario, all other cells are sensitivity. The five values and alpha were frozen in v1.

| Parameter | Value |
|---|---|
| User count | 1,000 (500 per arm), fixed (below) |
| User-effect variance sigma_u^2 | 1 |
| Daily-noise variance sigma_e^2 | 1 (marginal), which sets the unit of the outcome and of every effect size |
| AR coefficient phi | 0.52 |
| Weekly amplitude | 0.5 |
| alpha | 0.05, two-sided |
| Window and B | 14 days; B = 5,000 |

Reasons. sigma_u^2 = sigma_e^2 gives the user effect a visible share without tying it to any real metric. It does not enter the OLS trend rate and it does enter P2b. The amplitude is inert in the
additive form (section 7). phi = 0.52 is the value at which r1 is about the 24% of the first sketch (section 1). It is kept for continuity with the 15 to 35% band below and is not an empirical estimate. The paper's A/A pattern, trend interval
too wide, would need phi < 0 in this baseline [D11]. The sensitivity cell of section 7 produces that direction at phi = 0 (ratio 0.68 [D16]). The positive sign is used because the case is built on positively autocorrelated daily noise read as a trend, and the README
states that this baseline does not reproduce the paper's trend direction.

n = 1,000 is fixed. Marginal jackknife coverage is exact from the t distribution on n - 2 df (about 94.98%). Only analytic values were computed before the freeze.

The predictions were frozen in v1, and the hashes of v1 and of this file are committed in the pre-registration file before any operating-characteristic rate is read [Case 03, section 10].
A miss stays on record. Each prediction is scored for its own estimator and estimand. A value equal to a band end counts as inside, except at the strict upper bound of P6.

| Id | Cell | Prediction | Basis |
|---|---|---|---|
| P1 | User jackknife of b0, b1, L8; equal arms, balanced panel (fixture) | Jackknife variance = Welch variance x (n - 1)/(n - 2); pass or fail | Section 4; Case 03 P1 [Case 03, section 10] |
| P2a | Baseline, E-A, A/A | OLS's A/A rejection rate of b1 = 0 (t12 critical value) equals r1(phi), the Gaussian-limit value at the frozen AR coefficient, scored within 3 Monte Carlo SE. An earlier 15 to 35% band, set on 2026-11-09, is logged beside it as a statement about the AR coefficient | sigma_u^2 cancels; phi > 0 is anti-conservative |
| P2b | Same | Rejection of b0 = 0 equals the analytic r0(phi, sigma_u^2/sigma_e^2), within 3 MC SE | OLS misses the user effect |
| P3 | Baseline, E-B, A/A | The user-level jackknife's A/A coverage of the true value 0 is inside 93 to 97%, scored separately for b0, b1, the late-window lift and the joint region (ellipse, q = 5.9915) | Delete-one-user respects the randomisation unit |
| P4 | E-D, sharp-null cells (the seven listed below) | Rejection inside 5% plus or minus 3 MC SE at B_D replicates; hit if and only if inside, in all seven (below) | Exactness of the permutation test |
| P5 | Constant lift s = 0.2, b1 = 0: E-B on b1; E-D | E-B coverage of b1 = 0 inside 93 to 97%; E-D rejection inside the P4 band | No trend differs from no effect |
| P6 | U-shaped curve A (c_t^2 - S/14), peak to trough 0.2 (A = 0.2/42), b0 = b1 = L8 = 0: E-B; E-D | E-B coverage of b1 = 0 inside 93 to 97%; E-D rejection above the P4 upper bound, with B_D = 5,000 | E-D is not a test of b1 = 0 |

Values for the predictions, at the baseline. They were derived on 2026-12-23, before v1 was frozen, with Python 3.14.0 and numpy 2.5.5, from formulas alone:
- r1(0.52): 24.1275% in the Gaussian limit with t on 12 df, inside the earlier 15 to 35% band. The P2a score band at B = 5,000 is plus or minus 1.815 points (3 MC SE).
- r0(0.52, 1): 65.8591%. The P2b score band at B = 5,000 is plus or minus 2.012 points (3 MC SE).
- The simulated A/A rates of E-A and E-B, each with its MC SE, are read only after the pre-registration hash is committed.
- Covariance of the 14 daily contrasts: analytically K (sigma_u^2 + sigma_e^2 phi^|s-t|) with K = 1/500 + 1/500, which gives 8.000 x 10^-3 on the diagonal, 6.080 x 10^-3 at lag 1 and 4.001 x 10^-3 at lag 13 (the other entries follow from the same formula). The empirical covariance is read after the pre-registration hash is committed.
- P5 size against the standard error of b0_hat: 0.2 / 0.06937 = 2.88, at least 2, so the size stands. The analytic standard errors are 0.06937 for b0, 0.006281 for b1 and 0.07379 for L8.

Sizes of P5 and P6. s = 0.2 for P5 is at least twice the analytic standard error of b0_hat at the baseline, so that the cell shows an effect that is present beside a
trend that is absent. P6 uses the same 0.2, peak to trough, so that the two cells differ in shape rather than in size. The floor on B_D is 3,000 for P4, P5 and P6.

P2a. r1(phi) is the Gaussian-limit rejection of b1 = 0 under A/A, computed at the freeze from phi alone, with MC SE sqrt(r1 (1 - r1)/B) for the score. The earlier 15 to 35% band is logged beside it
and holds if and only if phi lies in about 0.34 to 0.68 (t12) [D11].

P4 band. Rejection inside 5% plus or minus 3 MC SE at the replicate count B_D that runs E-D, MC SE = sqrt(0.0475/B_D) (0.31 points at 5,000) [D5]; R is chosen with 0.05 (R + 1) an integer (R
= 999); hit if and only if inside. The seven cells are those with no effect on any day and no arm-by-day shock: the A/A baseline, the four phi cells, the weekly-amplitude cell and the
user-by-weekday cell. P4 is a hit only when all seven are inside.

Note on P2. The sources settle that 24% is the paper's OLS lift non-coverage, one minus 76% [D7]; it is not a trend rejection rate, as the
first sketch of this case called it. The paper's OLS trend coverage is 99%, a rejection near 1%, and
OLS declares a trend "far more often than nominal on one parameter and far less on the other". Under the section 7 generator the OLS A/A trend rejection depends on phi alone, because
sigma_u^2 cancels from b1_hat and RSS (section 4, D11).
P2a is therefore the OLS A/A trend rejection at phi > 0, scored through r1(phi).

Reported, not predicted: every other cell; coverage and width for b0, b1, L8 and the joint region (ellipse and rectangle) per estimator; power per shape against each estimator's own null; the
ship-rule branch rates at F; the user count below which the jackknife becomes unstable; E-C beside E-B. Also reported and not predicted: the arm-by-day cell, the covariance of the daily contrasts, the heavy-tailed sweep row and the cell "user-by-weekday effect, tau^2 = 2 sigma_e^2,
phi = 0, reported not predicted". Every rate carries B and
its MC SE. A result more than 3 MC SE from its nominal or analytic value is flagged and reported without adjudication.

Runtime. The permutation test is the heavy term. One E-D test at 1,000 users and R = 999 took a median of 0.065 s on the project owner's machine on 2026-12-29. The whole record run is on that machine, with 4 jobs
and a limit of 8 hours. A timing pilot projects the run before it starts, and the run does not start if the projection is over the limit. That projection is still open. The record run also waits for an independent code
review of the harness that leaves no serious fault open. The committed tables carry a meta file and hash. For scale only, Case 03's record run took 16,001.6 s with 4 jobs (results/case03/oc_meta.json), on a different workload.

## 11. Package functions this case requires

| Function | Input grain | Returns |
|---|---|---|
| `jackknife_variance(frame, unit_col, statistic)` in `inference/`, reused | user-day frame; unit is user or bucket | delete-one-unit variance of any statistic of the arm totals |
| `simulation/daily_panel.py` (`src/abforensics/simulation/daily_panel.py`) | generator parameters, child seed | the user-day panel of section 7. Functions: `simulate_daily_panel`, `true_effect`, `bucket_of`, `write_daily_panel`, `cmd_simulate`; settings: `DailyPanelConfig` |
| `inference/daily_trend.py`: `daily_trend_ols(frame)` | user-day frame | E-A: d_t, b0, b1, L8 and their OLS intervals |
| `daily_trend_jackknife(frame, unit_col)` | user-day frame | E-B and E-C: b0, b1, L8, intervals and the joint covariance |
| `monotone_trend_test(frame, n_perm, seed, xp=np)` | user-day frame | E-D: the p-value |
| `ship_rule`, reused with a `direction` argument | estimator results | the branch; 'benefit' ships when lo >= F |
| `bonferroni_rectangle`, reused [Case 03, section 11] | as in Case 03 | as in Case 03 |

Reused by the harness: the seeding rule, the rate and mean summaries and the default job count of Case 01, and the cache of Case 03. `estimands` in `inference/daily_trend.py` gives the truths of b0, b1 and L8 from a daily curve. Commands: `abf simulate case04`; `abf oc case04` and `abf run case04`.

## 12. Artefacts

Files: README.md, analysis.ipynb, decision_memo.md, data_contract.md, config.yaml and `data/manifests/case04.json` [Case 03, section 12]. In the README, decision memo and data contract,
every number is printed by a script from its table; `readme_values_check.py` reports 0 unmatched tokens on the README; `results/case04/` tables with meta file and hash; a test that fails when the committed manifest disagrees with `config.yaml`. The figure list is still open and is set when the documents are written. The decision memo carries a section on staged
rollout, argued from the late-window definition and the measured b1 results, with no stage-read number of its own.

## 13. Assumptions and unresolved risks

Stated in the README: the effect is a deterministic curve per shape on days 1 to 14; the panel is balanced; user effects and noise come from the section 7 generator and are not estimated from
real data; the AR noise is stationary; the daily effect is the absolute difference. Risks: the linear projection
summarises a non-linear curve and can mislead on shape; the jackknife needs enough users to be stable; the sharp-null test answers only the sharp null and, through centring, the constant
lift; no paper code or data exist to compare against; the paper's optional PrePost covariate adjustment is out of scope; the baseline
is one scenario by design. The baseline has no arm-by-day shocks, and no interval here that resamples users can account for them.

## 14. Acceptance criteria (definition of done)

1. Deterministic tests: S = 227.5; b0 equals the window mean and b1 a numerical least-squares slope on random curves; L8 = b0 + 3.5 b1 on every exactly linear curve; the step-curve values of
  [D4]; the user-level reduction; the P1 identity; the covariance identity of [D8] by an independent implementation; the permutation p-value equals (1 + count)/(1 + R) (identities to 1e-9
  relative [Case 03, section 10], the second implementation to 1e-6). Adding a common day shock leaves every d_t unchanged. Adding arm-by-day shocks leaves the user jackknife variance unchanged [D15]. The
  U-shaped curve has b0 = b1 = L8 = 0, and a constant lift leaves T unchanged.
2. Manifest truths match a second implementation to 1e-6, and the committed manifest agrees with `config.yaml`.
3. Every rate carries B and its MC SE, every bias its own MC SE; results more than 3 MC SE from nominal are flagged; every P-row is marked hit or miss in the README.
4. Regenerated tables are compared with committed ones semantically: same keys and rows, exact integers and labels, floats within tolerance, seed and B equal.
5. No sentence describes the simulated incident as real; diagnostics "flag" or "did not flag".
6. The README's two-minute sentence quotes the measured one-directional OLS trend rate of section 10.
7. `abf simulate case04` runs from a clean clone; `abf oc case04` and `abf run case04` exist. A rerun of one named unit that includes E-D, on the project owner's
  machine and from a clean checkout, agrees exactly with the committed tables, and the comparison reports a disagreement when a value is changed on purpose.
8. Tests pass on the project owner's machine and in the Windows CI job. The Linux CI jobs are read for information.
9. `readme_values_check.py` reports 0 unmatched tokens on the README, on the project owner's machine, before the case is published.

## 15. Sources

"Opened" says what was read, on 2026-12-22 unless another date is given.
- Haulk, Richardson, Soriano. Testing for Trends in Online Experiments. arXiv 2609.01973, 2026. Read directly; the 28-day extrapolation coverage was confirmed from its
  covariate-adjusted table. Source of the figures in section 7. Opened on 2026-12-22 (passages of the arXiv text): the injected-trend forms, the isotonic statistic, its
  one-sided cluster bootstrap and the jackknife algorithm.
- Soriano. Percent Change Estimation in Large Scale Online Experiments (PrePost). arXiv 1711.00562, 2017.
- Hohnhold, O'Brien, Tang. Focusing on the Long-term: It's Good for Users and Business. KDD 2015, cited for the scope boundary.
- Efron, Tibshirani. An Introduction to the Bootstrap, chapter 11 (the jackknife), 1993.
- Sadeghi, Gupta, Gramatovici, Lu, Ai, Zhang. Novelty and Primacy: A Long-Term Estimator for Online Experiments. arXiv 2102.12893. Opened: the arXiv abstract page (v1 of
  18 February 2021, the only version listed, comment "Submitted to the Technometrics Journal", no journal reference) and passages of the text (the difference-in-differences estimator of user
  learning, and a 14-day simulation with effect alpha exp(-beta t), beta = 1/3). Checked on 2026-12-23: a Google Scholar listing gives a journal version in Technometrics 64(4), 524 to 534, not checked against the publisher's page.
- Lipsitz, Laird, Harrington. Using the jackknife to estimate the variance of regression estimators from repeated measures studies. Communications in Statistics, Theory and
  Methods 19(3), 821 to 845, 1990, DOI 10.1080/03610929008830234. Opened: the publisher's abstract page, whose abstract states that a one-step jackknife variance estimator is asymptotically
  equivalent to the Liang and Zeger robust estimator. It supports E-B as a variance that clusters on the user. The statement that it cannot see arm-level shocks is this specification's [D15], not the
  paper's. The article body was not opened.
- Bartholomew. A test of homogeneity for ordered alternatives. Biometrika 46(1-2), 36 to 48, 1959, DOI 10.1093/biomet/46.1-2.36. Opened: the publisher's landing page
  (reference confirmed). The form of the statistic used in section 4 is taken from the Haulk et al. text, which attributes it to this paper. The article text was not opened.
- Andrews, D. W. K. Inconsistency of the bootstrap when a parameter is on the boundary of the parameter space. Econometrica 68(2), 399 to 405 (Econometric Society listing), 2000, DOI 10.1111/1468-0262.00114. Opened on
  2026-12-22: the Econometric Society page (reference confirmed). EconPapers lists the pages as 399 to 406. Support for not using the isotonic bootstrap. The randomisation test
  E-D does not rest on it. Opened on 2026-12-23: the author's copy of the article, whose introduction states that the bootstrap is not consistent when the true parameter is on a boundary of the parameter space defined by inequality constraints.
- Sen, Banerjee, Woodroofe, 2010 concerns the Grenander estimator and is withdrawn as support; it is not cited.
- Structure and conventions: the [Case 03 design specification](../03_when_time_becomes_the_unit/design_specification_v2.md).

## 16. Settled before the build

Settled by earlier decisions: one jackknife function serves Cases 02 to 04 with the user or bucket as unit; joint coverage of (lift, trend) is reported; A/A is the first row; extrapolation is out of
scope; B = 5,000; alpha 0.05 two-sided; the isotonic bootstrap is not used.

Settled in v1 on 2026-12-23:

| Decision | Answer | Reason |
|---|---|---|
| What P2 names | OLS A/A trend rejection at phi > 0, scored against r1(phi) | The target is falsifiable and matches the case's positively autocorrelated noise. Reported beside it: the user-by-weekday sensitivity cell of section 7, which shows the paper's trend direction at phi = 0 and is reported, not predicted |
| E-D statistic, level-invariant or level-sensitive | Order-restricted statistic on centred outcomes (level-invariant), maximum of both directions | It is the paper's competitor made two-sided, and it stays exact under a constant lift, which is the no-trend state that relabelling raw outcomes would not respect |
| How the weekly cycle acts | Additive cycle in the baseline, plus one treatment-by-weekday cell | The additive cycle cancels and shows that it cancels, and the extra cell carries the seasonal effect. Reported beside it: the user-by-weekday sensitivity cell of section 7, a user-specific weekly effect |
| Enrolment | All users enrol on day 1, a departure from an earlier design decision (section 3) | Day of exposure then equals calendar day, so each estimand has one clock |
| Decision margin | F = 0 | The rule separates positive from negative late lift, and no source gives another margin on this scale |
| P5 and P6 effect sizes | 0.2 flat for P5, 0.2 peak to trough for P6 | One magnitude for both, more than twice the standard error of b0_hat |
| Frozen baseline values | n = 1,000, sigma_u^2 = 1, sigma_e^2 = 1, phi = 0.52, amplitude 0.5 | Unit noise scale, a phi at which r1 is about 24% (section 10), a fixed user count |
| E-C bucket count | G = 50 | E-C uses t on G - 1 df, so G sets its critical values |
| Relabellings in E-D | R = 999 | 0.05 (R + 1) = 50 is an integer |
| User-count sweep points | 20, 50, 100, 200, 500 and 1,000, scored on E-B, with E-C reported at n >= 500 | They run from the small counts, where the ellipse falls short, up to the baseline |
| Primary joint region | The ellipse, with the Bonferroni rectangle reported beside it | An earlier decision asked for a joint region without naming its form |
| Bucket hash | A fixed hash of the user id, independent of assignment, used only as E-C's unit | The bucket must not depend on the arm |

## 17. Derived figures

- [D1] S = sum_{t=1..14} (t - 7.5)^2 = 2 (42.25 + 30.25 + 20.25 + 12.25 + 6.25 + 2.25 + 0.25) = 2 x 113.75 = 227.5; the closed form 14 (196 - 1)/12 = 227.5 agrees.
- [D2] c_t = t - 7.5 runs from -6.5 to 6.5 in steps of 1 and sums to 0, so the normal equations decouple (section 4).
- [D3] Mean of c_t over days 8 to 14 = (0.5 + 1.5 + 2.5 + 3.5 + 4.5 + 5.5 + 6.5)/7 = 24.5/7 = 3.5. So L8 = b0 + 3.5 b1 exactly for an exactly linear curve, and L8 = b0 + 3.5 b1 + rbar8 in
  general.
- [D4] Step curve: b0 = 7/14 = 0.5; sum_t c_t delta_t = 24.5, so b1 = 24.5/227.5 = 7/65 = 0.10769; b0 + 3.5 b1 = 0.5 + 0.37692 = 0.87692; L8 = 1; rbar8 = 0.12308.
- [D5] sqrt(0.05 x 0.95/5,000) = 0.003082, that is 0.31 points; sqrt(0.0475/5,000) gives the same 0.31 points for P4, and 5% plus or minus 3 MC SE is 4.08% to 5.92%.
- [D6] Chi-square on 2 degrees of freedom has P(X <= x) = 1 - exp(-x/2), so its 0.95 quantile is -2 ln 0.05 = 5.9915.
- [D7] 1 - 0.76 = 0.24 (the paper's OLS lift non-coverage, which is the 24% of the first sketch); 1 - 0.99 = 0.01 (OLS trend); 1 - 0.55 = 0.45 (OLS joint). The sources settle that the
  24% is the paper's lift non-coverage.
- [D8] Under the section 7 generator Cov(b0_hat, b1_hat) = K sigma_e^2 (1/(14 x 227.5)) sum_t c_t r_t = 0 by the symmetry t -> 15 - t. This needs a balanced panel, a stationary start of the
  AR noise and an effect curve common to all users.
- [D9] OLS design: X'X = diag(14, 227.5) because sum_t c_t = 0, so Var_OLS(b0) = s^2/14 and Var_OLS(b1) = s^2/227.5, with s^2 = RSS/12 (14 points, 2 parameters).
- [D10] Integrating the t density numerically gives P(T <= 2.1788) = 0.97500 on 12 df and P(T <= 2.4469) = 0.97500 on 6 df. For F(2, n), P(F <= x) = 1 - (1 + 2x/n)^(-n/2), so 2 F0.95(2,12) =
  12 (0.05^(-1/6) - 1) = 7.7706. The normal 0.975 quantile is 1.959964 [Case 03, section 4].
- [D11] Under A/A with sigma_e^2 = 1, the true over expected-OLS trend variance, (c'Phi c/227.5) / (tr((I - H) Phi)/12), is 0.575, 1.804 and 2.870 at phi = -0.3, 0.3 and 0.5. Re-simulated
  Gaussian limit, 200,000 draws per phi, t12 critical value (MC SE at most 0.11 points): rejection of b1 = 0 is 1.5, 5.0, 9.9, 13.3, 17.7, 23.0, 29.3, 36.8 and 44.9% at phi = -0.3, 0, 0.2,
  0.3, 0.4, 0.5, 0.6, 0.7 and 0.8, and 14.9% and 35.1% at phi = 0.34 and 0.68. Weekly cycle: sum_t c_t sin(2 pi (t + k)/7) / 227.5 = -0.0639, -0.0158, 0.0442 and 0.0709 at k = 0, 1, 2 and 3.
  These figures come from an earlier calculation and are not the record. For r1(0.52) and r0(0.52, 1) the record is section 10.
- [D12] U-shaped curve delta_t = A (c_t^2 - S/14). S/14 is the mean of c_t^2, so sum_t delta_t = 0 and b0 = 0. c_t^2 is symmetric under t -> 15 - t and c_t changes sign, so b1 = 0. By the same
  symmetry the mean over days 8 to 14 equals the mean over all days, so L8 = 0. c_t^2 runs from 0.25 to 42.25, so peak to trough is 42 A.
- [D13] sin(2 pi t/7) sums to 0 over any 7 consecutive days, so the treatment-by-weekday cell has b0 = 0 and L8 = 0, and b1 is s times the k = 0 value of [D11].
- [D14] r1 and r0 as one-dimensional integrals. The OLS rejection event is d'Q d > 0 with Q = u u' - (t^2/12)(I - H), u the unit vector along c (for r1) or along 1 (for r0) and t the t12 quantile.
  With d Gaussian with covariance C, C^(1/2) Q C^(1/2) has one positive eigenvalue l and non-positive eigenvalues -m_j, so the rate is P(Z_0^2 > sum_j (m_j/l) Z_j^2), which by Craig's form of the
  complementary error function is (2/pi) times the integral over theta from 0 to pi/2 of the product over j of (1 + (m_j/l)/sin^2 theta)^(-1/2). Under the baseline the noise is Gaussian, so the
  Gaussian-limit value is also exact at every n.
- [D15] An arm-by-day shock adds h_at to every user of arm a. The deviation of each user's summary from its arm mean is unchanged, and so is every delete-one-user deviation, so the jackknife
  variance is the same with and without the shocks while the estimate moves by the shock contrast. The same holds for buckets.
- [D16] User-by-weekday component alone: M_st = 1 when s ≡ t (mod 7), else 0. The paired days give c_k + c_(k+7) = 2k - 8 for k = 1 to 7, so c'Mc = 36 + 16 + 4 + 0 + 4 + 16 + 36 = 112. Also
  1'M1 = 28 and tr(M) = 14, so tr((I - H) M) = 14 - 28/14 - 112/227.5 = 11.508. The true over expected-OLS trend variance ratio is (112/227.5)/(11.508/12) = 0.51. In the sensitivity cell (tau^2 = 2 sigma_e^2) with the AR(1) part at phi = 0 the ratio is ((227.5 + 2 x 112)/227.5)/((12 + 2 x 11.508)/12) = 0.68. At phi = 0.3 the same cell gives about 0.92, too close to 1 for OLS's rejection to fall visibly below 5% at B = 5,000, which is why the cell sits at phi = 0.
- [D17] Gaussian baseline, equal arms. By P1 the jackknife variance is the Welch variance times (n - 1)/(n - 2), so marginal coverage is P(|T| <= 1.959964 sqrt((n - 1)/(n - 2))) with T on
  n - 2 df: about 94.1% at n = 20 and 94.98% at n = 1,000. Ellipse coverage is P(F(2, n - 3) <= q (n - 1)(n - 3)/(2 (n - 2)^2)) with q = 5.9915: about 92.3% at n = 20 and 94.0% at n = 50.
