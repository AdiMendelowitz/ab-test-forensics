# Data contract: Case 01

[README](README.md) · [Decision memo](decision_memo.md)

- All timestamps are UTC, and the experiment clock starts 2026-03-02T00:00:00Z (a Monday).
- `abf simulate case01` writes every table.
- The manifest at `data/manifests/case01.json` records seed, parameters, row counts and a content checksum per table.

## Tables

| Table | Grain | Keys | Source | Read by |
|---|---|---|---|---|
| `products` | one row per eligible product | `product_id` (int64, unique) | simulated | the composition checks and the older-batch exclusion |
| `assignments` | one row per routed product | `product_id` | simulated | the routing check and every estimator |
| `scans` | one row per scan | `event_id` (int64, unique); `product_id` | simulated, with incident | the dashboard population and the scan-level sample-ratio check |
| `packing_runs` | one row per run of the packing step | `product_id` (non-unique) | simulated | the packing-step and cycle-time guardrails |
| `finished_products` | one row per finished product | `finished_product_id` (int64, unique); `product_id` | simulated | the yield metric and the return guardrail |
| `scan_log_health` | one row per `supply_line` × `batch` × day | `supply_line`, `batch`, `day` | simulated monitoring table | scan-loss monitoring by supply line, batch and day |
| `truth` | one row per product | `product_id` | simulated; written for audit (the operating-characteristic runner computes the same quantities in memory) | no analysis in this case |

The scanner-reach counts in `scan_log_health` are pooled across arms, so they cannot measure capture by arm.

## Columns and event definitions

| Table | Columns and types | Event definition |
|---|---|---|
| `products` | `supply_line` (str: `A`, `B`, `C`); `batch` (str: `1` to `6`, or `untagged`); `country` (str); `pre_period_finished_28d` (int32) | attributes as of first eligibility |
| `assignments` | `arm` (str: `control`, `treatment`); `assigned_at` (datetime, tz-aware) | first arrival at the assembly stage, when the hash bucket is evaluated |
| `scans` | `scanned_at` (datetime); `station_version` (str: `v1` old station, `v2` new station) | the assembly station's scan as received by the scan log; none for products sent down the legacy manual route |
| `packing_runs` | `attempted_at` (datetime); `packing_step_error` (bool: the run raised a station error); `cycle_time_ms` (float, NaN when the station timing event is absent) | at least one run per eligible product, through the station or, for products sent down the legacy manual route, the legacy route; a run is a visit to the packing step and is not a finished product, so most runs end without one; cycle time comes from the station's timing event |
| `finished_products` | `finished_at` (datetime); `received_at` (datetime); `amount` (float); `returned_at` (datetime, NaT when not returned) | finished product; `received_at` is when the records pipeline delivered it; `returned_at` is within 14 days of `finished_at` |
| `scan_log_health` | `products` (int, products that reached the scanner); `event_loss_rate` (float) | 1 − logged scans / plant-side counts of products reaching the scanner |
| `truth` | `p_control`, `p_treatment` (float; equal for products sent down the legacy manual route); `y0`, `y1` (int8); `reached_scanner`, `scan_logged`, `in_older_batch` (bool) | potential outcomes, scanner-reach and incident flags |

## Time semantics

- `finished_at` is when the product was finished, and `received_at` is when it became visible to analysis.
- The outcome window is 7 days from `assigned_at`.
- Data for the interim look is complete at the end of its intake (day 14) + 7 days + 36 hours (2026-03-24T12:00Z).

## Joins (seed 20260928)

| Join | Result |
|---|---|
| `assignments` ⟕ `products` on `product_id` | 280,000 rows, none unmatched |
| `assignments` ⟕ `scans` on `product_id` | 233,889 products with a scan; 46,111 routed products without one: about 15% of each arm sent down the legacy manual route, plus about 4,200 new-station products from the older component batch (supply line A, batches 1 to 3) whose scan was lost |
| `assignments` ⟕ `packing_runs` on `product_id` | 364,031 packing-step runs, every product at least one |
| `finished_products` ⟕ `assignments` on `product_id` | 8,990 finished products, one per yielding product, none unmatched |

## Known missingness

| What is missing | Mechanism | By arm |
|---|---|---|
| Scan, for 15% of eligible products | the legacy manual route (`legacy_route_probability`); these products cannot be affected by the station, so their two potential outcomes are equal | arm-independent and expected |
| Scan, probability 0.35, for products the new station handles from the older component batch (supply line A, batches 1 to 3) | drawn at random within that batch; the incident (`incident.affects_arm` accepts `treatment`, `control` or both) | differential by arm |
| Product-level plant-side log | plant-side counts exist only as the aggregates behind `scan_log_health` | not available |
| Returns, up to 14 days after the finished product | the return guardrail is incomplete for finished products completed in the 14 days before any analysis clock | by clock, the same in both arms |
| Records delay, uniform on 0 to 36 hours | delivery latency, handled by the completion clock | non-differential, both arms |
| Cycle time | missing exactly where the scan is missing, which includes every run served by the legacy route | follows the scan |

## Data-generating constants

Module-level in `assembly_incident.py`, and none of them is sourced from a real production line. Change them and rerun.

- Supply line shares are 0.40 / 0.40 / 0.20 (B, A, C), and batch shares run from 0.04 to 0.30, rising with batch number.
- Yield logit offsets are +0.30 for supply line B, −0.30 for supply line A and −0.30 additional for batches 1 to 3 (config key `older_batch_logit_offset`), plus +0.25 per log(1 + pre-period finished products). The intercept is calibrated so the old-station rate is exactly the configured 3.2%.
- Pre-period finished products are zero-inflated negative binomial.
  - Structural zeros 0.70, plus a negative binomial with mean 2.0 and dispersion 0.8 whose own zero probability is 0.37, so 81% of products outside the older component batch have no pre-period finished product.
  - Supply line A batches 1 to 3 use 0.78 and 1.6, giving 87%.
- Packing-step error is 4% per run, and cycle time is log-normal (median 1,200 ms, sigma 0.35).
- Time from first eligibility to finished product is exponential (mean 20 h, truncated to the 7-day window), and amount is log-normal (median 48, sigma 0.60).
- Return probability is 5% per finished product, uniform over 14 days and identical by arm.
- Routing is a hash of product id with a salt drawn from the seeded generator and recorded in the manifest (`realised.hash_salt`).
- Each block of the generator (covariates, arrival times, routing salt, station handling, outcomes, scan loss, finishing time) draws from its own random stream. Every per-product quantity is drawn by inverse CDF from a fixed number of uniforms per product, so a parameter change moves only what depends on it.
- Config values are validated on load, with an error naming the key.
