# Data contract: Case 02

[README](README.md) · [Decision memo](decision_memo.md)

`abf simulate case02` writes one untracked parquet file per table under `data/generated/case02/`. The manifest at `data/manifests/case02.json` records seed, parameters, row counts and a content checksum per table.

The schema details below were read from the generated files (seven tables, 35 columns, no nulls, every row count equal to the manifest's `row_counts`) and can be recomputed after `abf simulate case02`.

## Provenance

Baselines are observed and resampled, while assignment and treatment responses are simulated.

- The base population is the EB-NeRD small variant (Ekstra Bladet News Recommendation Dataset, `train` split: 15,143 users, 232,887 logged page views, 18 to 25 May 2023).
- EB-NeRD retained only active users, those with 5 to 1,000 clicks over 18 May to 8 June 2023 and at least 5 in-view articles (Kruse et al. 2024, section 2.3.1).
- Raw data stays untracked under `data/raw/`, and `abf simulate case02` regenerates the per-user and per-in-view frames locally from the reader's own download.
- Identifier columns are listed by type, and the other columns carry their observed minima and maxima.

## Tables

| Table | Grain | Keys | Columns and types | Event definition | Source |
|---|---|---|---|---|---|
| users | one row per draw; 115,200 rows | draw_id (int64, 0 to 115199; 115,200 distinct values) | user_id (int64; 15,138 distinct values in the committed run); device_type (int64, 1 to 3); is_subscriber (bool); pre_period_clicks_21d (int64, 5 to 1896) | a draw of one base-population user, with `user_id` kept as an attribute | real covariates from the EB-NeRD base; the 21-day click history from `history.parquet` supplies `pre_period_clicks_21d` |
| assignments | one row per draw; 115,200 rows | draw_id (int64, 0 to 115199) | arm (large_string; values control and treatment); assigned_at (timestamp[us], 2023-05-18 07:00:01 to 2023-05-25 06:53:37) | the arm of the draw | simulated assignment over real users |
| impressions | one row per in-view article; 19,149,136 rows | impression_id (int64, 1 to 19149136); draw_id (int64, 0 to 115199) | article_id (int64); impression_time (timestamp[us], 2023-05-18 07:00:01 to 2023-05-25 06:59:58); article_age_hours (float32, -0.7394444346427917 to 127629.1953125) | the case's impression is an in-view article of a logged page view | control arm real; treatment arm simulated on the same users' rows by suppression δ, which removes old-tier in-views (the oldest age tercile) |
| clicks | one row per clicked in-view; 1,775,722 rows | impression_id (int64, 3 to 19149124); draw_id (int64, 0 to 115199) | clicked_at (timestamp[us], 2023-05-18 07:00:01 to 2023-05-25 06:59:58); received_at (timestamp[ns], 2023-05-18 07:02:46.628858015 to 2023-05-26 18:51:59.927817830) | the case's click is a clicked in-view | control arm real; treatment arm simulated by `click_lift` τ on retained in-views |
| feedback | one row per feedback action; 156,770 rows | impression_id (int64, 31 to 19149136); draw_id (int64, 0 to 115199) | action (large_string; values hide and not_interested); feedback_at (timestamp[us], 2023-05-18 07:00:01 to 2023-05-25 06:59:56) | the negative-feedback guardrail event | simulated in both arms: EB-NeRD carries no "hide" or "not interested" action, so the `feedback` table is simulated by the mechanism described in the README (Negative-feedback guardrail), and every guardrail figure is labelled simulated |
| telemetry_health | one row per day × arm; 16 rows | day (timestamp[us], 2023-05-18 00:00:00 to 2023-05-25 00:00:00); arm (large_string; values control and treatment) | inviews (int64, 325839 to 1598280); clicks (int64, 29298 to 140719) | daily in-view and click totals per arm | simulated monitoring table |
| truth | one row per base-population user; 15,143 rows | user_id (int64; 15,143 distinct values) | expected_inviews_control (double, 5.0 to 2187.0); expected_clicks_control (double, 1.0 to 155.0); expected_user_rate_control (double, 0.016666666666666666 to 0.4); expected_feedback_control (double, 0.0006720343740097047 to 47.64773776602846); expected_inviews_treatment (double, 4.4 to 2079.6); expected_clicks_treatment (double, 0.8712499999999999 to 144.73000000000013); expected_user_rate_treatment (double, 0.0162404317626031 to 0.41); expected_feedback_treatment (double, 0.0006720343740097047 to 41.179317526683896); guardrail_multiplier (double, 0.004118733945739114 to 6.526963271613037) | expected potential in-views, clicks, user rate and feedback under each arm, per user | audit only; truths are computed once per scenario over the finite population and written to the manifest |

## Time semantics

`impression_time` is real, and `received_at` adds the 0 to 36 hour pipeline delay, identical across arms. Three schema facts are recorded without investigating their cause:

- `article_age_hours` is float with a minimum of −0.74, so at least one in-view precedes its article's `published_time` under the case's definition of age (`impression_time` minus `published_time`).
  - A count over the `train` split's 2,585,747 in-views finds 641 (0.025%) with a negative age, from −0.74 to −0.0003 hours. All sit below the first age tercile cut of 2.03 hours and so outside the old tier.
  - 19 in-views sit exactly on the old-tier cut, which is 33,249 seconds or 9.235833333333334 hours (9.2358 rounded), so the treatment of ties cannot move more than 19 in-views between tiers.
  - The count and the tier assignment both compute age in float64 as `impression_time` minus `published_time`, in seconds divided by 3600 (`load_base` and `build_base` in `src/abforensics/simulation/ranking_incident.py`). The float32 `article_age_hours` column is a stored copy that does not decide the tier.
- `received_at` is `timestamp[ns]` while every other timestamp column is `timestamp[us]`.
- `received_at` runs to 2023-05-26 18:51:59.927817830 against a last `clicked_at` of 2023-05-25 06:59:58.

The timestamps are naive and record no time zone. The window boundaries are `assigned_at` from 2023-05-18 07:00:01 to 2023-05-25 06:53:37 and `impression_time` from 2023-05-18 07:00:01 to 2023-05-25 06:59:58, and each user's observed 7-day rows form the control arm.

## Joins

- `draw_id` is the key of `users` and `assignments` (one row per draw) and a column of `impressions`, `clicks` and `feedback` (repeating once per in-view, click or action), with `user_id` kept as an attribute.
- `impression_id` links `clicks` and `feedback` to `impressions`, and `user_id` links `users` to `truth`.
- Row counts across each join, measured on 16 November 2026 on the committed run, matched in full with none unmatched:
  - impressions to users on `draw_id`: 19,149,136
  - clicks to impressions on `impression_id`: 1,775,722
  - feedback to impressions on `impression_id`: 156,770
  - users to truth on `user_id`: 115,200 (many-to-one)
- `impression_id` is unique in `impressions` and `user_id` in `truth`, so no join adds rows, and the manifest's `row_counts` gives the pre-join count of every table.
- Draws are sampled with replacement, so at 57,600 per arm each population user is drawn 3.80 times per arm on average. `users` holds 115,200 draws (57,381 control and 57,819 treatment in the committed run) that cover 15,138 of the 15,143 population users, and `truth` holds one row per population user, with no repeats across draws.

## Known missingness

No null in any of the 35 columns. Two mechanisms differ in kind:

- Suppression changes the event population. Treatment-induced event removal is part of the simulated intervention: in the treatment arm, suppression δ removes each of a user's old-tier in-views (the oldest age tercile) independently with probability δ, never the user's last in-view, and a removed in-view takes its click with it.
- Delivery latency delays visibility. The `received_at` delay of 0 to 36 hours is identical across arms, and the analysis waits for completion before reading any outcome.

The population excludes users without a click, since every logged user has at least one in the 7 days (zero-click share 0.000), so E1 is clicks per reading user.

## Manifest

`data/manifests/case02.json`, with keys `case`, `abforensics_version`, `seed`, `scenario`, `parameters`, `config`, `expected_relative_lift_clicks_per_user`, `expected_relative_lift_ctr`, `expected_relative_lift_user_rate`, `expected_relative_lift_inviews_per_user`, `expected_relative_lift_feedback_per_user`, `control_clicks_per_user`, `control_ctr`, `control_user_rate`, `control_feedback_per_inview`, `truths_are`, `base`, `raw_md5`, `realised`, `row_counts`, `files`, `content_sha256`.
