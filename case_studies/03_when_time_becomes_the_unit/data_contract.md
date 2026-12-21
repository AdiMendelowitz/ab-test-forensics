# Data contract: Case 03, when time becomes the treatment unit

The load series is real (Open Power System Data, German hourly load). The incentive, its effect and its rebound are simulated, and no operator ran this experiment. Raw slices are never committed: `scripts/fetch_opsd.py` downloads the package file and writes each slice locally, and only the manifests, the surrogate parameters and the aggregate tables are tracked.

## Tables and files

Each row names one table or file, its grain and its source.

| Table | Grain | Keys | Event definition | Source |
|---|---|---|---|---|
| `data/raw/opsd/opsd_de_load_<year>.csv` (local only, years 2016 to 2019) | one UTC hour | `utc_timestamp` | total load in Germany in the hour, as published on the ENTSO-E Transparency Platform | OPSD Data Package Time series, version 2020-10-06, DOI 10.25832/time_series/2020-10-06, file `time_series_60min_singleindex.csv` |
| `data/manifests/case03_2019.json`, `case03.json` (2018), `case03_2017.json`, `case03_2016.json` | one slice | `year` | the fetch of one calendar year | written by `scripts/fetch_opsd.py` |
| `data/surrogate/case03_2018.json` | one fitted surrogate | none | hour-of-week profile plus an AR residual fitted on the 2018 slice, for clean-clone smoke runs only | `scripts/fit_surrogate_case03.py` |
| `results/case03/oc_aa.csv` (510 rows), `oc_effect.csv` (7,148), `oc_robustness.csv` (1,386) | one operating-characteristic cell for one estimator and variance method | series, cell, L, k, w, delta, rho, outcome, estimator, method | rates over B = 2,000 assignment draws of one cell | `uv run abf oc case03` on the author's machine (the record run) |
| `results/case03/oc_truths.csv` (2,376 rows) | one estimator's truth in one cell | L, k, w, delta, rho, estimator | the estimand averaged over the hours that estimator retains, beside the all-hours references | the same run |
| `results/case03/oc_meta.json` | one record run | none | the provenance of the four tables | the same run |

The analysed year's manifest is `data/manifests/case03_2019.json`. The specification names `case03.json` as the manifest of the analysed year, and the build departs from that wording by keeping `case03.json` for the 2018 slice.

## Raw slice and manifest columns

The slice has two columns: `utc_timestamp` (ISO 8601, UTC) and `DE_load_actual_entsoe_transparency` (float, MW). A manifest holds these keys, with their types.

| Key | Type | Meaning |
|---|---|---|
| package, package_version, doi, source, source_file_name, timestamp_column, load_column, attribution | string | what was fetched and how to cite it |
| source_sha256, slice_sha256 | string (hex) | sha256 of the downloaded file and of the slice |
| column_names | list of strings | the two columns of the slice |
| source_column_count, year, row_count, missing_count | integer | counts for the slice |
| first_timestamp, last_timestamp, slice_file | string | the first and last UTC hour and the slice path |
| expected_rows_override | integer or null | null unless the test hook `--expected-rows` replaced the calendar count; reported, not used by any flag |

## Results tables: `oc_aa.csv`, `oc_effect.csv`, `oc_robustness.csv`

The 45 columns of the header row are listed in order. Rates are floats in the unit interval and are written as percentages in the READMEs. A blank cell means the quantity is undefined for that row.

| Column | Type and range | Definition |
|---|---|---|
| series | string | `opsd_2019`, `opsd_2017`, `opsd_2018` or `simulated` |
| cell | string | `aa` (no effect) or `effect` |
| L | integer | epoch length in hours: 1, 2, 4, 6, 12 or 24 |
| k | integer | carryover order in hours: 1, 2 or 4 in effect cells, and 0, 1, 2 or 4 in A/A rows |
| w | integer | washout in hours: 0, 1, 2 or 4 |
| delta | float | treated-hour reduction share: 0 in A/A rows, else 0.01, 0.02 or 0.05 |
| rho | float | share that returns: 0 in A/A rows, else 0, 0.5 or 1 |
| outcome | string | `adjusted` or `unadjusted` |
| estimator, method, estimand | string | the comparator, its variance method and its target (tau_0, tau_p, tau_1 or a pair) |
| extension | boolean | true where k exceeds L, which carries no optimality or coverage claim |
| rule_registered | boolean | true on the rows registered for the ship rule (E-B); reported, not used by any flag |
| epochs, B, n_used | integer | epochs in the design, assignment draws scheduled and draws used by the estimator |
| excluded_share | float, 0 to 1 | share of scheduled draws excluded from the rates |
| truth | float, log scale | the estimator's own truth in the cell |
| bias, bias_mc_se | float, log scale | mean estimate minus truth, and its Monte Carlo SE |
| coverage, coverage_mc_se | float, 0 to 1 | coverage of the truth (of zero in A/A rows) and its Monte Carlo SE |
| rejection, rejection_mc_se | float, 0 to 1 | rejection of the estimator's null and its Monte Carlo SE |
| rejection_kind | string | `type_i` where the null is true, `power` where it is false |
| mean_half_width | float, log scale | mean half-width of the 95% interval |
| ship, hold, continue and their `_mc_se` | float, 0 to 1 | rule branch rates, filled on the rows that carry a rule branch |
| n_fallback, n_no_variance, n_undefined, n_below_min | integer | draws that fell back to another variance, had no variance, returned no estimate, or had fewer than 30 qualifying epochs per arm |
| mean_qualifying_first, mean_qualifying_second | float | mean qualifying epochs per arm (E-F, E-G and E-H) |
| flag_bias, flag_coverage, flag_rejection | boolean | the value sits more than 3.0 MC SE from 0, 95% or 5%; the rate flags use the MC SE at the nominal value |
| coverage_p_exact, rejection_p_exact | float, 0 to 1 | exact binomial p-value of the rate against its nominal value; reported, not used by any flag |
| coverage_q_bh, rejection_q_bh | float, 0 to 1 | the Benjamini-Hochberg adjusted value of that p-value across the table; reported, not used by any flag |

A test is one coverage rate or one rejection rate with a nominal value, so a row carries up to two tests. The A/A table holds 852 tests, the effect table 7,038 and the robustness table 2,412.

## Truths table: `oc_truths.csv`

One row per estimator in each cell: L, k, w (integers), delta, rho (floats) and estimator (string) are the key. truth, ref_tau_0, ref_tau_p, ref_tau_1 and gap are floats on the log scale: the estimand averaged over the hours that estimator retains, the three all-hours references, and the gap between the truth and the reference. A results row joins to its truth on (L, k, w, delta, rho, estimator). A results row with no truth row would be a defect, and none is expected because every cell has one truth row per estimator.

## Meta file: `oc_meta.json`

| Key | Type | Meaning |
|---|---|---|
| abforensics_version, case, code_sha256, source_sha256 | string | version, case key, code fingerprint and package file sha256 |
| complete | boolean | whether every unit finished |
| epochs | map, L to integer | epochs per epoch length |
| flags | map, table to counts | tests, flagged and expected false flags if every rate sat at nominal |
| grid, settings | map | the grid of L, k, delta, rho and w, and the harness settings (B, exact replicates, resamples, minimum qualifying epochs, flag threshold) |
| library_versions, run | map | library versions, and the machine, python, jobs and seconds of the record run, with per-unit seconds |
| oc_seed, replicates | integer | the operating-characteristic seed and B |
| only | string | the unit selector passed to the harness, `all` for the record; reported, not used by any flag |
| series, source | list of strings | the series and sources run |
| series_seed, slices, tables, units | map | the surrogate seed, the slice sha256 per year, the row count per table and the cached unit files |

## Time semantics, joins and missingness

The series and the epochs are indexed on UTC hours, which have no missing or doubled hour at the clock changes. The baseline h is keyed on the Europe/Berlin local hour of week derived from the UTC stamp, so an epoch can straddle a local-day boundary (design specification, item O4). Each analysed year is adjusted with a baseline fitted on the year before it (2018 for 2019, 2016 for 2017, 2017 for 2018).

There are no joins between the tables beyond their shared keys. The baseline joins each hour to its local hour of week.

Known missingness is handled as follows:

- The fetch script asserts the calendar row count for the year (8,760 rows, or 8,784 for the leap year 2016), unique consecutive UTC hours and no missing load value for each slice. It stops with the counts printed if any assertion fails, and every manifest records missing_count 0.
- In the tables, a draw that leaves an arm empty or has fewer than 30 qualifying epochs per arm is excluded from that estimator's rates, and the share excluded is printed beside each rate (excluded_share, n_no_variance, n_below_min), so no rate is silently conditional. Exclusions are counted per arm-independent draw and are not differential by arm, because the assignment draw itself defines both arms.
- n_fallback counts the draws in which a non-positive one-dependent variance fell back to another variance (E-B's value in E-C, the Welch value in E-H).
- n_undefined counts the scheduled draws in which the estimator returned no estimate, because an arm had no retained hour, an arm or a group had fewer than two units, or the assignment was constant (for the joint test, no result).

The manifest hashes are:

- `data/manifests/case03_2019.json` for the analysed year, slice sha256 c6b8bc83fa08;
- `case03.json` (2018), slice sha256 3e69aaee5868;
- `case03_2017.json`, slice sha256 9f9bbe34ef73;
- `case03_2016.json`, slice sha256 2dd5fb8a3809;
- the package file, sha256 6a7f2bc57131.

The record run's seed, B, grid, code sha256 and library versions are in `results/case03/oc_meta.json`.
