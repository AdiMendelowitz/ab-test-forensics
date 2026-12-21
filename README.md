<h1 align="center">
<picture>
<source media="(prefers-color-scheme: dark)" srcset="assets/readme/dark/banner.svg">
<img src="assets/readme/light/banner.svg" width="100%" alt="ab-test-forensics">
</picture>
</h1>

<p align="center">
<picture>
<source media="(prefers-color-scheme: dark)" srcset="assets/readme/dark/hero.svg">
<img src="assets/readme/light/hero.svg" width="100%" alt="Experiment Forensics: measuring how A/B tests reach the wrong decision. Does the comparison in front of you still have a causal interpretation?">
</picture>
</p>

<p align="center">
<a href="case_studies/01_lost_logs_found_lift/README.md"><picture>
<source media="(prefers-color-scheme: dark)" srcset="assets/readme/dark/btn-case01.svg">
<img src="assets/readme/light/btn-case01.svg" width="240" alt="Read Case 01">
</picture></a>
<a href="#quick-start"><picture>
<source media="(prefers-color-scheme: dark)" srcset="assets/readme/dark/btn-run.svg">
<img src="assets/readme/light/btn-run.svg" width="240" alt="Run it locally">
</picture></a>
</p>

<p align="center">
  <a href="https://github.com/AdiMendelowitz/ab-test-forensics/actions/workflows/ci.yml"><img alt="CI status" src="https://github.com/AdiMendelowitz/ab-test-forensics/actions/workflows/ci.yml/badge.svg"></a>
  <img alt="Python 3.12 to 3.15" src="https://img.shields.io/badge/python-3.12%20%7C%203.13%20%7C%203.14%20%7C%203.15-3776AB">
  <img alt="Licence: MIT" src="https://img.shields.io/badge/licence-MIT-informational">
</p>

<p align="center">
  <a href="case_studies/01_lost_logs_found_lift/README.md">Case 01 investigation</a> ·
  <a href="case_studies/02_metric_that_told_two_stories/README.md">Case 02 investigation</a> ·
  <a href="case_studies/03_when_time_becomes_the_unit/README.md">Case 03 investigation</a>
</p>

<p align="center">
  <a href="#cases-at-a-glance">Cases at a glance</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#standards">Standards</a> ·
  <a href="https://blog.adimendelowitz.dev/">Blog</a>
</p>

<p align="center">
<picture>
<source media="(prefers-color-scheme: dark)" srcset="assets/readme/dark/lead-case01.svg">
<img src="assets/readme/light/lead-case01.svg" width="100%" alt="Reading only the logged scans gives a 10.7% false-positive rate, where intent-to-treat keeps 5.1%. Dot plot of three rates for the dashboard reading and intent-to-treat; the numbers are in the Case 01 operating characteristics table below.">
</picture>
</p>

<p align="center">
<picture>
<source media="(prefers-color-scheme: dark)" srcset="assets/readme/dark/stats-case01.svg">
<img src="assets/readme/light/stats-case01.svg" width="100%" alt="10.7%; false positives under a true null, nominal 5%; 85.8%; coverage of the 95% interval, nominal 95%; 33.0%; runs where the bound clears the +1.0% floor; chi-square 85.6; scan-level SRM flags, routing chi-square 0.38">
</picture>
</p>

> [!NOTE]
> Every case is simulated or semi-synthetic, with a known ground truth. No real production incident is involved.

Reproducible case studies in how online experiments produce the wrong decision, and how the author suggests handling it. Most A/B testing material teaches how to obtain `p < 0.05`; this repository starts one step earlier:

> Does the comparison in front of you still have a causal interpretation?

- Each case is an incident investigation, with bias, coverage and false-positive rate measured by repeated simulation. Analytic figures are labelled as such.
- Every result the package returns states its estimand (or that it has none, for a diagnostic), its assumptions and its warnings.
- No estimator returns a ship decision. Each case's decision rule is scored separately, as the rates at which it ships, holds or continues across simulated replicates.

## Cases at a glance

<p align="center">
<a href="case_studies/01_lost_logs_found_lift/README.md"><picture>
<source media="(prefers-color-scheme: dark)" srcset="assets/readme/dark/case-01.svg">
<img src="assets/readme/light/case-01.svg" width="49%" alt="Case 01: Lost Logs, Found Lift. Can we trust the data?">
</picture></a>
<a href="case_studies/02_metric_that_told_two_stories/README.md"><picture>
<source media="(prefers-color-scheme: dark)" srcset="assets/readme/dark/case-02.svg">
<img src="assets/readme/light/case-02.svg" width="49%" alt="Case 02: The metric that told two stories. Are we estimating the right quantity?">
</picture></a>
<br>
<a href="case_studies/03_when_time_becomes_the_unit/README.md"><picture>
<source media="(prefers-color-scheme: dark)" srcset="assets/readme/dark/case-03.svg">
<img src="assets/readme/light/case-03.svg" width="49%" alt="Case 03: When time becomes the treatment unit. Is the design valid for the system?">
</picture></a>
<picture>
<source media="(prefers-color-scheme: dark)" srcset="assets/readme/dark/case-04.svg">
<img src="assets/readme/light/case-04.svg" width="49%" alt="Case 04: specification planned">
</picture>
</p>

| Case | Failure mechanism | Symptom | Measured consequence | Valid read | Evidence |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 01, simulated | Scans lost for one component batch on the new-station side, so the dashboard compares only products with a logged scan | Routing SRM check passes (chi-square 0.38), scan-level SRM check flags (chi-square 85.6) | Under a true null the dashboard reading rejects at 10.7% (MC SE 0.4) at nominal 5% | Intent-to-treat on all routed products, 5.1% (MC SE 0.3) | [Case 01](case_studies/01_lost_logs_found_lift/README.md#operating-characteristics) |
| 02, real readers (EB-NeRD), simulated treatment | Users are randomised and impressions are analysed as independent trials, and the treatment moves the denominator | A narrow click-through interval, with in-views per user down 5.29% | Across 400 A/A splits of real users the naive test rejects a true null in 16.8% of splits (MC SE 1.9 points) | User-level delta-method interval, 4.5% in the same splits (MC SE 1.0 points), with the decision read on clicks per eligible user | [Case 02](case_studies/02_metric_that_told_two_stories/README.md) |
| 03, real hourly load (OPSD, 2019), simulated incentive | Hours inside one epoch share a coin, and an hour-level test treats them as independent | An hour-level interval that is too narrow | The hour-level test (E-A, unadjusted) rejects a true null in 53.0% of 2,000 assignment draws with 24-hour epochs (MC SE 1.1 points) | Epoch-level jackknife (E-B, w = 0), covering zero in 95.2% (MC SE 0.5 points) | [Case 03](case_studies/03_when_time_becomes_the_unit/README.md) |

<sub>Case 03 rates are conditional on the one year of load data. Rates come from the operating-characteristic tables in `results/`, quoted in each case README.</sub>

<details>
<summary><strong>Build status of each case</strong></summary>

- Case 01 is built. Data regenerates from `config.yaml` on Windows 11 and Linux, and tables on Windows 11 (dates and commits in the case README).
- Case 02 is built, with notebook, README, decision memo and data contract committed.
- Case 03 is built, with results on main.

</details>

The cases follow one chain of questions.

```mermaid
flowchart LR
    %% source: case table above
    Q1["Can we trust the data?"] --> Q2["Are we estimating the right quantity?"]
    Q2 --> Q3["Is the design valid for the system?"]
    Q1 -.-> C1["Case 01: lost scans"]
    Q2 -.-> C2["Case 02: ratio metrics"]
    Q3 -.-> C3["Case 03: time as the unit"]
```

### 01 · Lost Logs, Found Lift

- An assembly line with two stations and a faulty scanner stands in for an online experiment: product = user, the two stations = the legacy and redesigned checkout widget, scan = render event and finished product = completed order.
- Scans are lost for one component batch on the new-station side, so the team's dashboard comparison covers only products with a logged scan.
- The sample ratio mismatch (SRM) check does not flag routing (chi-square 0.38), and the scan-level SRM check flags the scans (chi-square 85.6).
- The intent-to-treat (ITT) estimate stays valid and the triggered estimate does not.

<details>
<summary><strong>Case 01 figures</strong></summary>

<p align="center">
  <img src="case_studies/01_lost_logs_found_lift/figures/case01-mechanism.svg" width="720" alt="Case 01 mechanism: random routing feeds both the intent-to-treat analysis of all routed products, which stays valid, and a population of logged scans from which new-station scans for one component batch are missing, so the scan-level SRM check flags and the triggered estimate is invalid.">
</p>
<p align="center"><sub><em>Missing scan records change which products appear in the dashboard comparison, while routing is unaffected.</em></sub></p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="case_studies/01_lost_logs_found_lift/figures/fig3_naive_vs_itt-dark.png">
    <img src="case_studies/01_lost_logs_found_lift/figures/fig3_naive_vs_itt.png" width="720" alt="Case 01: the intent-to-treat relative lift on routed products is +1.9% (95% interval −2.2% to +6.1%), while the relative lift among products with a logged scan, read on complete data, is +5.5% (+0.96% to +10.3%), against a +1.0% ship threshold.">
  </picture>
</p>
<p align="center"><sub><em>Case 01, a simulated experiment, one selected illustrative run (seed 20260928), complete data (the day-14 dashboard reading is in the case README): the same experiment reads +1.9% on all routed products and +5.5% on products with a logged scan, so the choice of population decides the result.</em></sub></p>

</details>

<details>
<summary><strong>Case 01 operating characteristics</strong></summary>

Measured across 5,000 simulated experiments per scenario; rates in per cent, Monte Carlo (MC) SE in percentage points, in parentheses.

| Measure | Dashboard reading (products with a logged scan, day 14) | Intent-to-treat, the primary estimand (routed products) |
| :--- | ---: | ---: |
| False-positive rate under a true null, nominal 5% | 10.7% (0.4) | 5.1% (0.3) |
| Coverage of the decision-relevant lift by the 95% interval | 85.8% (0.5) | 94.7% (0.3) |
| Lift bound clears the +1.0% floor, blockers and guardrails ignored (true lift +3.0% among products that reach the scanner, +2.55% ITT) | 33.0% (0.7) | 11.1% (0.4) |

- Row 1 is scenario B (null, with the incident). Rows 2 and 3 are scenario D (true lift +3.0% among products that reach the scanner, with the incident).
- Under the same null (scenario B), the dashboard rate is 4.5% (0.3) against 0.92% (0.14) for ITT.
- The true lift is above the floor in scenario D, so clearing it is correct there. The lost scans add 20.3 points of the dashboard rate (paired MC SE 0.6, scenario D minus C).
- The dashboard reading applies the +1.0% floor to the triggered lift. With the bound rescaled to the ITT lift, its rate is 30.3% (MC SE 0.6; `results/case01/oc_scenarios.csv`, scenario D, column `rule_ship_rate_itt_scale`).

<sub>Source: the [Operating characteristics](case_studies/01_lost_logs_found_lift/README.md#operating-characteristics) and Result sections of the Case 01 README, regenerated by `uv run abf oc case01`.</sub>

</details>

[Read the investigation](case_studies/01_lost_logs_found_lift/README.md) · [Read the decision memo](case_studies/01_lost_logs_found_lift/decision_memo.md) · [Read the staged-rollout analysis](case_studies/01_lost_logs_found_lift/rollout/README.md)

Read the Case 01 blog posts, [part I](https://blog.adimendelowitz.dev/ab-test-forensics/lost-logs-found-lift-part-1.html) · [part II](https://blog.adimendelowitz.dev/ab-test-forensics/lost-logs-found-lift-part-2.html) · [part III](https://blog.adimendelowitz.dev/ab-test-forensics/lost-logs-found-lift-part-3.html)

### 02 · The metric that told two stories

- A user-randomised, event-analysed ratio metric with heavy-tailed exposure and a treatment-induced denominator shift.
- The notebook states three estimands side by side, compares the delta-method, jackknife and bootstrap intervals, and measures the naive interval's Type I error (B = 2,000 per scenario).

[Read the investigation](case_studies/02_metric_that_told_two_stories/README.md) · [Read the decision memo](case_studies/02_metric_that_told_two_stories/decision_memo.md) · [Case 02 blog post, The case of the ranking that's gone rank](https://blog.adimendelowitz.dev/ab-test-forensics/two-faced-metric-part-1.html)

### 03 · When time becomes the treatment unit

- An epoch-randomised experiment on real hourly German load data from 2019, with a simulated and disclosed incentive and carryover. No operator ran it.
- An hour-level analysis that ignores the shared coin inside each epoch is compared with an epoch-level jackknife and a washout, and with three further variance strategies. Predictions were frozen before any operating-characteristic rate was read (B = 2,000 assignment draws per cell).
- The committed tables are the author's record run. A CI workflow re-ran the same command and its tables agreed under the declared tolerance (details in the Case 03 README).

[Read the investigation](case_studies/03_when_time_becomes_the_unit/README.md) · [Read the decision memo](case_studies/03_when_time_becomes_the_unit/decision_memo.md)

## What the cases share

- The analysed population is defined before the data are read, and any selection after randomisation keeps the arms comparable (Case 01).
- Variance estimates account for the assignment design and the dependence within a unit (Case 02 and Case 03).
- In Case 03 the randomised unit is an epoch, a run of consecutive hours that share one coin.

<details>
<summary><strong>Phase 2 roadmap</strong></summary>

- CUPED under covariate drift and leakage
- Continuous peeking and sequential tests
- Metric governance and delayed outcomes
- Time-varying effects (trend testing, novelty and primacy)
- Heterogeneity on real randomised data
- Interference between units
- A guardrail measured on real negative-feedback data

</details>

<details>
<summary><strong>What each case contains</strong></summary>

| Artefact | Purpose |
| :--- | :--- |
| `README.md` | Decision, unit hierarchy, estimand, evidence, blockers |
| `analysis.ipynb` | The investigation, importing only from the package |
| `decision_memo.md` | One page for the decision owner |
| `data_contract.md` | Tables, keys, units, event definitions |
| `figures/` | The investigation's figures |
| `config.yaml` | Seed, design and incident parameters |

</details>

## Quick start

Requires git and [uv](https://docs.astral.sh/uv/); uv provides the Python version pinned in `.python-version`.

Install and run the tests:

```bash
git clone https://github.com/AdiMendelowitz/ab-test-forensics.git
cd ab-test-forensics
uv sync --locked --group dev
uv run pytest                 # fast suite, under a minute on a laptop
uv run pytest -m slow         # coverage, bias and seed-rule simulations, about three minutes on two cores
```

Reproduce a case (Case 01 shown):

```bash
uv run abf simulate case01    # regenerate the case's data from its config and seed
uv run abf run case01         # execute the notebook headless
uv run abf oc case01          # operating characteristics, tables in results/case01/ (a long run; resumes if interrupted)
```

To reproduce the numbers quoted here exactly, check out the release tag named in the changelog before running.

> [!IMPORTANT]
> - Case 01 runs on a fresh clone with no download.
> - Case 02 needs the EB-NeRD small dataset under `data/raw/ebnerd_small` before `uv run abf simulate case02` (source and licence terms in `case_studies/02_metric_that_told_two_stories/README.md`). `uv run abf simulate case02 --synthetic` runs without it.
> - Case 03 needs Open Power System Data, which `scripts/fetch_opsd.py` fetches.
> - The `--synthetic` runs are smoke runs on a fitted surrogate, so their numbers do not reproduce the committed tables.

Python 3.14 is the development version, and CI tests 3.12, 3.13, 3.14 and 3.15.

## Standards

- Every decision estimator is scored by repeated simulation, with B stated and a Monte Carlo standard error for every rate (beside it, or as a stated range for a sweep table). The runner is `abf oc <case>`, and no case is complete before its tables exist.
- Every case declares whether its data are simulated, semi-synthetic or real randomised data, and why.
- SRM is a diagnostic, and a validity verdict needs more than a passing check.
- Incidents are described as plausible mechanisms.

<details>
<summary><strong>Repository layout</strong></summary>

```text
src/abforensics/    diagnostics, inference, metrics, simulation, reporting, results
tests/unit/         fast, CI
tests/simulation/   slow, run before a case is declared done
case_studies/       one folder per case
data/manifests/     seed, true effect, parameters and checksums per generated dataset
scripts/            data fetch scripts, such as fetch_opsd.py
results/            operating-characteristic summary tables, one folder per case
```

- Generated data and the replicate cache are untracked and rebuilt by the commands above. Raw downloads are fetched as each case README describes.
- The summary tables under `results/` are tracked because the case READMEs cite them.

</details>

## Author and licence

Adi Mendelowitz · [blog](https://blog.adimendelowitz.dev/)

The code is under the MIT licence (see `LICENSE`).

<details>
<summary><strong>Data sources and licences</strong></summary>

- Case 01 data are simulated.
- Case 02 uses EB-NeRD under its general licence terms (research, non-commercial). The raw data are not redistributed, and committed files hold aggregates only (`case_studies/02_metric_that_told_two_stories/README.md`, Data provenance).
- Case 03 uses Open Power System Data, Time series package, version 2020-10-06 (https://doi.org/10.25832/time_series/2020-10-06), not redistributed.

</details>
