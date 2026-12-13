# usage-report

Local Codex CLI usage, shown in OpenAI API value and ChatGPT/Codex subscription credits.

Version 2.2.0 (2026-12-14); see [CHANGELOG.md](CHANGELOG.md).

Price usage from local rollout files, rebuild weekly quota cycles per account,
render a self-contained HTML report, and write a data brief for a social-post chart.
Usage collection reads only files already on disk: no provider API calls, CLI
invocations, or quota polling. The API price fetcher downloads the public pricing
page; the bundled subscription snapshot records the published credit table and
Fast multipliers.
**USD means API-equivalent value, not money paid.**

**Python 3.9+ · Standard library only · [Apache-2.0](LICENSE)**

## Quick start

Run from the project directory. The default account uses `CODEX_HOME`, falling
back to `~/.codex`; its rollout files must already exist under `sessions/`.

```bash
python3 scripts/fetch_prices.py
python3 scripts/collect.py
python3 scripts/render.py
```

These write `prices.json`, `out/usage.json`, and `out/report.html`. Open the HTML
in a browser with JavaScript enabled; no web server is needed. For a preview,
open the included [example report](examples/report.html), which uses synthetic data.
Regenerate its [sample data](examples/usage.sample.json) with `python3 examples/make_sample.py`.

The report (Traditional Chinese UI with English technical keys) has a sticky
header with section tabs — 總覽 Overview, 月度總覽 Monthly, 每日/每週趨勢 Trends,
模型與 3× 加權 Models, 帳號 Accounts, 工作階段 Sessions, 明細 Details — plus a
7 / 14 / 30 天 / 全部 date range, account filter pills and an **額度加權 3× ↔
原始 API 價值** toggle (defaulting to quota-weighted draw with an always-visible
mode banner and a 3-pillar hero comparison card: 實際扣抵額度, 原始 API 價值, and
3× 額度優惠省下). KPI cards show tokens split into uncached / cached / output with
a cache-hit badge, and active accounts with their latest weekly quota utilization.
Charts are SVG with hover/keyboard tooltips and click-to-toggle legends: monthly
raw-vs-weighted grouped bars; daily stacked bars by model (or by token type) with
the weekly quota % line and, in weighted mode, a dashed raw-value outline; weekly
raw-vs-weighted bars; a model-mix donut; and raw-vs-weighted bars per model. Tables
(monthly totals, models, weekly windows, cycles, plan capacity, top sessions, top
days, daily details, pricing) are sortable and searchable, with secondary ones in
collapsible sections. Dark/light theme follows the system preference and is
remembered in `localStorage`. The page has no external dependencies (no CDN, web
fonts or images) and opens offline. All displayed times use the viewer's browser
zone.

By default, daily data starts 14 days before today, with today included; collect
with `--since` for a longer history so the report's 30 天 / 全部 ranges have data. Cycle
statistics and plan capacity cover all collected data. Weekly comparisons show
the latest five resets per account independently of those date ranges.

### Multiple accounts

Give each home a distinct label. Each path is a Codex home containing `sessions/`.

```bash
python3 scripts/collect.py --home work=/path/to/codex-home personal=/path/to/codex-home-2
python3 scripts/render.py
```

Alternatively, use `--accounts-root` for a directory containing account homes,
with `--accounts` to select child directory names.

### Date range and time zone

Dates are inclusive. `--tz` is a fixed, whole-hour UTC offset; it controls the
collector's daily buckets and the social brief. The HTML uses the viewer's time zone.

```bash
python3 scripts/collect.py --since 2026-09-01 --until 2026-09-14 --tz 8
python3 scripts/render.py
```

For a report you will share, collect with `--redact-homes` before rendering:

```bash
python3 scripts/collect.py --redact-homes
python3 scripts/render.py --theme dark
```

This redacts `meta.homes`. Account labels and usage remain; `meta.prices_overrides`
can still contain a local path. Review the JSON and embedded report data before sharing.

### Quota weighting (gpt-6.3-astra 3×)

[prices.quota.json](prices.quota.json) maps models to their Codex subscription
quota multiplier. A model with multiplier *N* gives *N*× the weekly quota of a
standard 1× model for the same API-equivalent value, so its **quota-weighted
draw** is `usd / N` (quota weight `1/N` per raw API dollar). `gpt-6.3-astra` is
3×; every other model defaults to 1×. The raw API value (`usd`) is never changed:
model buckets, cycles, weekly windows and sessions carry `usd_quota_weighted`
(and `credits_quota_weighted`, `quota_boosted_requests`) next to it, and
`meta.quota_weights` records the table that was applied.

```json
{"default_multiplier": 1,
 "models": {"gpt-6.3-astra": {"quota_multiplier": 3, "label": "6.3 astra 3x"}},
 "prefix_rules": []}
```

An entry may carry `effective_from` / `effective_until` (UTC ISO date or time) to
limit a promotion to a period; `prefix_rules` (`{"prefix": "gpt-7", "quota_multiplier": 2}`)
cover model families, the longest prefix winning and an exact model entry beating
any prefix. Use `--quota-weights FILE` to apply another table.

### Archives

`--auto-archive` adds every detected archive root as `*=DIR`: the
`$USAGE_REPORT_ARCHIVE_ROOT` list (`:`-separated) or `~/.codex-archive`. It can be
combined with `--extra-sessions`; a directory named twice is scanned once, a
rollout found both live and archived (plain or `.zst`) is read once with the live
copy winning, and reliable usage records are de-duplicated by `response_id`.

```bash
python3 scripts/collect.py --accounts-root ~/.codex-accounts --extra-sessions '*=~/.codex-archive' --since 2026-01-01 --tz 8
```

Large scans parse rollout files in parallel worker processes (up to 12; set
`USAGE_REPORT_WORKERS=1` for a sequential scan). Results are replayed in file order,
so parallel and sequential scans give identical output.

### Runs and capacity

The read-only `runs.py` commands print JSON to stdout:

```bash
python3 scripts/runs.py codex /path/to/rollout.jsonl
python3 scripts/runs.py claude /path/to/transcript.jsonl
python3 scripts/runs.py capacity --home plus=/path/to/CODEX_HOME
```

`codex` reports each rollout's session, model, effort, event span, tokens from
the same provider scanner as `collect.py`, command count, and union of paired
command intervals. Unpaired events make command busy time `NOT-MEASURED` with
a reason. Primary five-hour and secondary weekly snapshots include first and
last percentages, reset times, and a delta only when both samples are in the
same window.

`claude` streams transcripts line by line. It takes the maximum of each usage
field for each `message.id`, then sums across unique API messages. The raw
`block_sum_output_tokens` remains available for comparison; model IDs, effort
fields present in the transcript, compactions, and timestamp bounds are shown.

`capacity` scans `sessions/` for each labeled Codex home, plus any
`--extra-sessions` roots. It groups weekly quota samples by `resets_at` values
within 900 seconds of each other (one window; see "Weekly window accounting")
and five-hour samples by ten-minute reset boundaries, then
attributes token records in each observed interval by model and effort. It
reports input, cached, output, uncached, and `billable_*` tokens per observed
quota percentage point. A window is `partial` unless local samples cover
0→100%. This is a local benchmark; usage on other machines is invisible.
`collect.py` also stores `capacity` windows in `out/usage.json`, excluding any
window whose first sample falls before that account's `--account-from` date in
the collector's `--tz` zone. The report's plan capacity table shows median tokens
per 1% by account, window kind,
model, and effort. A window qualifies only when it is complete (observed 0→100%)
and one model-effort group accounts for at least 75% of its input tokens. Partial
and mixed windows are excluded; the table shows the qualifying window count, the
first and last qualifying window start dates in the viewer's browser zone, and
the number of complete mixed windows excluded for each kind.
`current` stores each account's latest locally observed weekly used percentage,
reset time, last token record time, and number of report cycles. These values
are independent of the daily date filter. Older usage JSON without these
members still renders, with a short unavailable note in each section.

### Common CLI flags

| Script | Flags | Purpose |
| --- | --- | --- |
| `collect.py` | `--home`, `--accounts-root`, `--accounts` | Select one or more account homes. |
| `collect.py` | `--since`, `--until` | Set inclusive date boundaries. Cycles keep their full observed intervals. |
| `collect.py` | `--windows`, `--baseline-account` | Last N observed weekly windows per account (default 5); ratio baseline defaults to the first selected account. |
| `collect.py` | `--last-days`, `--cycle-days` | Set daily/cycle lookback when `--since` is absent; daily defaults to 14 days; cycles default to all collected data. |
| `collect.py` | `--account-from` | Set an account's start date with `LABEL=YYYY-MM-DD`; see limitations below. |
| `collect.py` | `--tz` | Set the daily bucket UTC offset; default: 0. |
| `collect.py` | `--prices`, `--out`, `--redact-homes` | Select price JSON, output directory, and home-path redaction. |
| `collect.py` | `--extra-sessions` | Extra session roots per account, `LABEL=DIR` (repeatable) or `*=DIR` with one child per account label; also `$USAGE_REPORT_EXTRA_SESSIONS` (entries separated by `:`). Each root uses the `YYYY/MM/DD/rollout-*.jsonl` layout and may hold zstd-compressed `rollout-*.jsonl.zst` (needs the `zstd` binary). Example: an archive of older rollouts at `~/.codex-archive/<label>/sessions`. A rollout found live and archived is read once (live copy wins). |
| `collect.py` | `--auto-archive` | Also scan `$USAGE_REPORT_ARCHIVE_ROOT` or `~/.codex-archive` as `*=DIR`; never double counts. |
| `collect.py` | `--quota-weights` | Quota multiplier table; defaults to `prices.quota.json` next to `--prices`. |
| `collect.py` | `--top-sessions` | Number of top sessions (rollouts) by API value kept in `sessions` (default 200). |
| `collect.py` | `--subscription-prices` | Select the ChatGPT/Codex credit and Fast multiplier snapshot; defaults to `prices.subscription.json`. |
| `collect.py` | `--complete-pct`, `--min-samples`, `--min-tokens` | Cycle thresholds; defaults: 95%, 20 samples, 20 million input tokens. |
| `fetch_prices.py` | `--from-file`, `--out` | Parse a saved pricing page or choose the price JSON output. |
| `render.py` | `--in`, `--out`, `--title`, `--theme`, `--data-url`, `--quota-weights` | Select JSON, HTML output, title, default theme (`auto`/`light`/`dark`), live JSON URL, or the fallback quota table for older JSON. |
| `brief.py` | `--by`, `--days`, `--accounts`, `--day-accounts`, `--phase`, `--split` | Choose chart variant, data filters, phase labels, and a model-switch marker. |

## How it works

### Local data sources

The Codex provider scans `sessions/YYYY/MM/DD/rollout-*.jsonl` under each home,
and `rollout-*.jsonl` / `rollout-*.jsonl.zst` under any `--extra-sessions` root.
It reads per-request `token_usage_record` events. For older rollouts without
those events, it uses deltas of `token_count.info.total_token_usage`.

Quota samples come from `rate_limits.primary` or `rate_limits.secondary` when
`window_minutes` identifies a weekly window (at least 10,000 minutes; pro and
promax report it in `primary` with `secondary` null, plus reports a 300-minute
`primary` and the weekly `secondary`). Samples whose `limit_id` is neither
absent nor `codex` (for example `premium`) are separate meters and are only
counted in `credits.<account>.limit_id_counts`. Cycles are grouped per account by
`resets_at` with a 900-second tolerance: concurrent sessions report the same
reset with seconds-to-minutes of jitter, while an early reset moves `resets_at`
by hours or days and starts its own window.
Daily quota consumption sums increases in each window's running maximum.

Legacy `token_count` totals are cumulative snapshots. The first snapshot in a
rollout can inherit a large baseline from a fork or resumed session, so it is
not automatically counted as new usage; the collector uses its
`last_token_usage` contribution when available and deltas thereafter. During
the rollout format transition, a file may contain both `token_count` and
`token_usage_record`; legacy events before the first usage record are retained,
and overlapping legacy events after that point are ignored.
Forked files that contain reliable `token_usage_record` events use those records
alone, because Codex can replay the parent's historical `token_count` stream into
the child file. Reliable records are also de-duplicated by `response_id` across
rollout files because a fork can replay the same request with a new timestamp.
For older fork siblings that have only legacy counters, identical same-tier delta
segments sharing one `forked_from_id` are counted once. This removes only exact
replays; divergent branches are retained.

Event timestamps: some forked or subagent rollouts stamp every event with one
identical outer timestamp (the file-creation time). Only such files, or an event
stamped more than an hour before its own turn started, are re-timed to the
turn's `task_started.started_at`. A long turn whose events run hours after its
start keeps the real event times (v1 moved them onto the turn start, which put
hours of usage into one hour and left the following hours empty).

Each token record also carries `service_tier`: `standard`, `fast`, or `unknown`.
The historical `priority` setting is normalized to `fast`. A tier in the usage
event is preferred; otherwise the provider uses the surrounding
`thread_settings_applied` timeline. Records with no tier evidence are priced at
Standard and remain visible in the `unknown` breakdown.

### Pricing

- [scripts/fetch_prices.py](scripts/fetch_prices.py) extracts standard-tier tables
  from the OpenAI pricing page and caches short/long-context rates in `prices.json`.
- [prices.subscription.json](prices.subscription.json) stores the published
  subscription credit rates, model-specific Fast multipliers, and the current
  API Standard reference rates used for credit comparison. The credit
  conversion currently uses the published/promotional Sol rates of
  `$4 / $0.40 / $20`, so it displays approximately **25 credits per $1** for
  Sol, matching the other published models. OpenAI does not document this as
  an official credit-to-API billing rule; it is an approximate comparison and
  may change when the promotion changes.
- The official Fast rules are model-specific: GPT-5.6/Astra and GPT-5.5 use
  2.5× subscription credits, while GPT-5.4 uses 2×. API Fast/Priority pricing is
  separate and is never mixed into the subscription credit calculation.
- Requests with input **above 272,000 tokens** use the long-context column and the
  model key `<model>[1m]`. The threshold is stored in `long_context_threshold`.
- [prices.overrides.json](prices.overrides.json) fills unpublished model/context
  prices when that context has no input rate. Published contexts take precedence.
  Applied entries appear in `meta.prices_overrides_used`; the included overrides
  also price `codex-auto-review` at `gpt-5.6-luna` rates (no published rate exists).
- `long_context_rule` in the overrides file fills a missing long column for the
  listed model prefixes (currently `gpt-5.6` and `gpt-6`: 2x input/cached/cache
  write and 1.5x output, as the model pages state for prompts over 272K input
  tokens). An explicit long column on the page or in `models` wins over the rule;
  rule entries appear as `<model>/long (rule)` in `meta.prices_overrides_used`.
  Other missing long-context rates fall back to short-context rates.
- `aliases` in the overrides file price a model id the page does not publish at
  another model's rates (for example the bare Codex shorthands `sol`, `terra`,
  `astra`, and `gpt-6-terra` / `gpt-6.1-astra`); applied aliases appear as
  `<model> = <target> (alias)` in `meta.prices_overrides_used`. The overrides also
  price `claude-opus-5-5` from Anthropic's published rates.
- Models absent from the price table are priced at the price file's
  `fallback_model` and listed in `meta.unpriced_models` (requests, input, output,
  `priced_as`); `collect.py` also prints a warning. Refresh the table with
  `scripts/fetch_prices.py` when a new model appears.
- `usd` prices uncached input, cached input, and output separately.
  `usd_standard` prices the same tokens at short-context rates.
  `billable_uncached`, `billable_cached`, and `billable_output` weight each token
  type by its long/short price ratio, so social-chart bars follow the pricing rule.
- `credits_standard` prices all tokens at the published subscription Standard rate;
  `credits` applies the observed Fast multiplier; `credits_fast` isolates the
  estimated Fast/priority credit consumption; and `api_usd_from_credits` maps those
  credits to the model-specific current API Standard reference rates in
  `meta.api_reference_prices`.

To work offline, keep the cached prices or explicitly select the bundled snapshot:

```bash
python3 scripts/collect.py --prices prices.bundled.json
```

### HTML report

The report embeds JSON, CSS, JavaScript, SVG charts, and tables in one HTML file.
It includes period totals, daily usage, weekly quota cycles, complete-cycle
medians, subscription credit/Fast summaries, and expandable details and pricing
tables.

- Dates use the **viewer's browser time zone**, rebuilding local days from UTC
  `hourly` buckets. Edge days can be partial; fractional-hour zones have only
  hour-level precision at day boundaries. Older JSON without hourly buckets and
  UTC cycle timestamps must be recollected.
- Token labels use **K/M/B** units, with exact counts available on hover.
  Each model key, including `[1m]`, has separate columns; empty model groups hide.
- Multiple accounts have filter pills (several can be selected). Single-account
  mode hides them. The theme follows the system unless the viewer picks one with
  the header toggle (自動 / 淺色 / 深色, stored in `localStorage`); `--theme`
  sets the default.
- The embedded JSON is a slimmed copy (per-tier breakdowns dropped, floats
  rounded); `usage.json` stays complete.
- Weekly medians use raw complete-cycle USD, including mixed-model usage.
  The optional `summary.per_model_full_window` section scales qualifying cycles
  to 100% before averaging: at least 50 consumed quota points and one base model
  responsible for at least 75% of input tokens.

For HTML served by a web server, fetch updated JSON once at page load:

```bash
python3 scripts/render.py --data-url usage.json --out out/report.html
```

The URL resolves relative to the HTML URL. The embedded snapshot remains the
fallback on failure. Cross-origin URLs require CORS; local file access may block
fetching. Without `--data-url`, the report makes no network requests.

## Output schema

`out/usage.json` includes the following sections. Selected field names:

| Section | Fields / nesting |
| --- | --- |
| `credits` | account → `first_balance`, `lowest_balance`, `spent`, `spent_at_or_over_100`, `spent_below_100`, `possible_topups`, `balance_samples`, `limit_id_counts`, `rate_limit_reached_type_counts`, `credit_flags` |
| `meta` | `provider`, `generated`, `generated_utc` (UTC snapshot timestamp), `accounts`, `homes`, `plans`, `since`, `until`, `cycle_since` (null for all data), `windows`, `baseline_account`, `account_from`, `tz_offset_hours`, `long_context_threshold`, `prices`, `prices_source`, `prices_fetched_at`, `prices_overrides_used`, `unpriced_models`, `reset_tolerance_seconds`, `extra_session_roots`, `subscription_prices`, `subscription_prices_source`, `credits_per_api_usd`, `service_tier_counts`, `service_tier_source_counts`, `complete_pct`, `notes` |
| `daily` | date → account → model key; account-level `_usage_pct` |
| `hourly` | UTC hour → account → model key; account-level `_usage_pct` |
| `cycles` | `account`, `plan`, `start`, `end`, `start_utc`, `end_utc`, `peak_at`, `peak_at_utc`, `resets_at_utc`, `hours`, `start_pct`, `peak_pct`, `end_pct`, `consumed_pct`, `complete`, `input`, `output`, `usd`, `usd_per_pct`, `usd_standard`, `usd_standard_per_pct`, `credits`, `credits_per_pct`, `credits_standard`, `credits_fast`, `api_usd_from_credits`, `api_usd_from_credits_per_pct`, `by_model` |
| `summary` | `per_model_full_window`, `per_era_full_window`, `method` |
| `current` | account → `weekly_used_percent`, `weekly_resets_at_utc`, `last_record_utc`, `latest_quota_sample_utc`, `cycles_in_period` |
| `weekly_windows` | Last N reset windows per account, with quota-funded and over-limit metrics, partial reasons and payload credit evidence. |
| `account_comparison` | Per-1% metrics and baseline ratios matched by recency rank. |
| `sessions` | Top rollouts by raw API value inside the daily range: `account`, `session_id`, `rollout`, `archived`, `forked`, `start_utc`, `end_utc`, `hours`, tokens, `requests`, `usd`, `usd_quota_weighted`, `credits`, `models`. `meta.sessions_total` counts all sessions in range. |
| `capacity` | account → observed five-hour/weekly windows with `kind`, `first_sample_time`, `last_sample_time`, `partial`, `consumed_percent`, `by_model_effort` and per-1% tokens. Windows starting before that account's `meta.account_from` date in the collector's `tz_offset_hours` zone are excluded. |

Model buckets in `daily`, `hourly`, and `cycles[].by_model` share:
`model`, `context`, `input`, `cached`, `output`, `requests`, `usd`, `usd_standard`,
`billable_uncached`, `billable_cached`, `billable_output`, `credits_standard`,
`credits`, `credits_fast`, `api_usd_from_credits`, `usd_quota_weighted`,
`credits_quota_weighted`, `quota_boosted_requests`, `fast_requests`,
`standard_requests`, and `unknown_requests`. Account/day buckets and cycle
`by_model` maps also carry `_service_tiers` with the same aggregate fields.

## Social-post chart

Choose the audience's UTC offset when collecting, then generate a Markdown brief.
Create the output directory first; `brief.py` does not create it.

```bash
mkdir -p .dispatch
python3 scripts/brief.py --in out/usage.json --by model --out .dispatch/data-brief.md
```

**Variant A** (`--by model`, the default) stacks daily billable tokens by model key.
For **variant B**, stack them by read, cache read, and write (output):

```bash
python3 scripts/brief.py --in out/usage.json --by type --out .dispatch/data-brief.md
```

Both use the line **full-weekly-quota API value = USD ÷ quota % × 100**.
`--min-pct` suppresses line values below 5% by default. Use `--days`, `--accounts`,
and `--day-accounts` to select comparable observations; `--phase` labels summary
tiles and `--split` marks a model switch. `--tz-label` changes header text only.

Hand the brief and the matching [image-generator prompt](references/imagegen-prompts.md)
to an image-capable agent. Every number must come from the brief. Read the image
back and verify its numbers and labels before publishing.

## Use as a skill

Copy this entire project folder into your agent's skills directory, keeping
[SKILL.md](SKILL.md) at the folder root alongside the scripts, price files, and
references. The skill describes the collection, reporting, and chart handoff workflow.

## Accuracy and limitations

- **This machine only.** Usage on other machines is invisible. Compare complete
  cycles observed locally from 0% to 100%; a `complete` badge only means the observed
  peak reached `--complete-pct` (95% by default), even if observation began above 0%.
- Cycles retain their full observed intervals and can extend beyond the selected
  daily range. Sparse or low-token cycles are filtered by the cycle thresholds.
- `input` includes cached tokens; `output` includes reasoning tokens. Cache writes
  are not counted because rollout files provide no counter.
- Plan tier in the weekly comparison table is the logged `plan_type`, which can
  disagree with the actual subscription tier; verify it against account records.
- Service tier is not available on every historical request. Unknown records are
  shown and conservatively priced at Standard; Fast totals are therefore a lower
  bound for periods with missing tier evidence.
- Old rollouts use cumulative-total deltas with a fork-safe first snapshot;
  per-request attribution depends on the information available in those logs.
- `--account-from` filters token records and cycle starts, but currently does not
  filter daily/hourly quota samples. Quota percentages can therefore include earlier usage.
- Daily quota percentages sum across accounts and resets, so they can exceed 100%.
  The brief's extrapolated line is an estimate based on each selected day's usage.

### Weekly window accounting

`weekly_windows` lists the last `--windows N` windows by reset time for each
account, independent of `--since`, `--until` and `--cycle-days`; the explicit
account start-date filter still applies. Sparse windows
remain visible with `partial: true` and `partial_reasons`. `complete` retains the
configured peak threshold; it does not prove full local coverage.

Records through the first sample reporting 100% weekly usage or
`rate_limit_reached` are `quota_funded`; later records in the observed interval
are `over_limit`. Per-1% and full-window estimates use quota-funded records.
A zero observed percentage increase yields null per-1% values.
`credits`, `credits_standard`, and `credits_fast` are price-table estimates,
not purchased credits. Observed credit balances (`rate_limits.credits.balance`)
are reported per window in `credits_balance` and per account in the top-level
`credits` object: `spent` is the decrease of the running minimum of the balance
over time (concurrent sessions report stale balances, so summing every drop
overcounts), split into `spent_at_or_over_100` and `spent_below_100` by the
weekly used percent of the sample that showed the decrease; a balance above
every earlier observation is listed in `possible_topups`. The account object also
counts `limit_id`, `rate_limit_reached_type` and `has_credits`/`unlimited` flags. `purchased_credits_used` is the decrease between the
first and last credit balance observations at or after the cutoff; it is null
with a reason when evidence is missing or the balance increases. Purchases
during an interval can obscure spending. These are sampled boundaries, not
provider billing attribution. Missing exhaustion evidence can leave over-limit
usage unrecognized.

`account_comparison` matches accounts by recency rank (latest with latest),
retaining each reset timestamp and plan; dates and workloads may differ.
Input and output tokens and USD per 1% are compared with `--baseline-account`;
a missing or zero baseline yields null ratios with a reason.
The effort-based `capacity` view retains weekly windows but excludes token
records after their observed exhaustion cutoff, with `exhaustion_at_utc` and
`over_limit_records` recording the boundary and excluded record count. Five-hour
windows are unchanged. Missing flags or 100% samples can hide an over-limit stretch.
Cycle statistics, summaries and capacity use all collected data by default;
`--cycle-days N` or `--since`/`--until` narrows those statistics. Daily and hourly
charts keep the 14-day default. Daily `_usage_pct` retains the `--min-samples`
threshold for each reset window. The weekly table uses quota-funded USD per 1%
and matches the baseline by recency rank.

## Providers

Only `codex` is supported today (`--provider codex`). To add a provider, create
its module under [scripts/providers/](scripts/providers/) and register its `NAME`
in `PROVIDERS` in [scripts/providers/__init__.py](scripts/providers/__init__.py).
Use [scripts/providers/codex.py](scripts/providers/codex.py) as the interface reference:

- `parse_homes(specs)`, `default_homes(args)`, `expand_root(root, names=None)` return
  a mapping of account labels to home paths.
- `scan(homes)` returns `(records, ratelimits)`. Records contain
  `(ts_iso_utc, account_label, model, input_tokens, cached_input_tokens, output_tokens, request_input_size, service_tier, tier_source)`.
  Rate limits map account labels to `(ts_iso_utc, used_percent, resets_at_epoch, plan)` samples.

## Contributing

Keep changes focused. Never commit `out/`, `.dispatch/`, real user paths, or private
rollout data. Use synthetic or redacted examples. Before opening a PR, compile the scripts:

```bash
python3 -m py_compile scripts/collect.py scripts/brief.py scripts/fetch_prices.py scripts/render.py scripts/providers/__init__.py scripts/providers/codex.py
```

## License

[Apache License 2.0](LICENSE). Copyright 2026 Ligren, Inc. See [NOTICE](NOTICE).
