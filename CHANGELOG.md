# Changelog

## 2.2.0 — 2026-12-14

- Report UX redesign (Raw API vs 3× Quota-Weighted clarity + Monthly breakdown):
  - Default mode switches to `weighted` (`實際扣抵額度（額度加權）`) with an always-visible live mode banner explaining what every chart/table is showing.
  - New 3-pillar hero comparison card side-by-side: (1) 實際扣抵額度（額度加權） with observed weekly quota % sum & equivalent 100% weekly cycles, (2) 原始 API 價值（官方牌價）, and (3) 3× 額度優惠省下 (dollar & % savings).
  - New Monthly section (`#monthly`) with grouped bar chart (原始牌價 vs 實際扣抵) and sortable table across all observed `YYYY-MM` months (active days, active accounts, observed quota % & equivalent 100% cycles, weighted draw, raw API value, 3× savings, requests, top model).
  - Model weighting bars (`#weight-bars`) now label `原始牌價` and `實際扣抵` inline, chart headers carry live active-metric pills, and account cards surface both weighted draw and raw API value explicitly.

## 2.1.0 — 2026-12-13

- Quota weighting: new `prices.quota.json` (gpt-6.3-astra = 3× Codex quota). Every
  model bucket, cycle, weekly window and session gains `usd_quota_weighted =
  usd / multiplier` (plus `credits_quota_weighted`, `quota_boosted_requests`); the
  raw API value is unchanged and `meta.quota_weights` records the applied table.
  Entries support `effective_from` / `effective_until` and prefix rules.
- Prices: added `gpt-6.3-astra`, `gpt-6.2-astra` and `gpt-6.2-sol` from the public
  pricing page (existing rates unchanged); `aliases` in `prices.overrides.json`
  price the Codex shorthands `sol` / `terra` / `astra` and `gpt-6-terra` /
  `gpt-6.1-astra`; `claude-opus-5-5` override; subscription credit entries for the
  new Astra models derived at 25 credits per $1.
- Archives: `--auto-archive` (`$USAGE_REPORT_ARCHIVE_ROOT` or `~/.codex-archive`);
  duplicate roots are scanned once; live/archived copies are still read once.
- Sessions: `sessions` lists the top rollouts by API value (`--top-sessions`).
- Speed: large scans parse rollouts in parallel processes and replay the results in
  file order (identical output; `USAGE_REPORT_WORKERS=1` for sequential).
- Report: redesigned from scratch — zh-TW UI, sticky section tabs, 7/14/30/全部
  range, account pills, raw ↔ 3×-weighted toggle, KPI cards, interactive SVG
  charts (daily stacked bars + quota line, weekly raw-vs-weighted, model donut,
  per-model weighting bars), sortable/searchable tables, system-aware dark mode
  persisted in localStorage, no external dependencies.

## 2.0.0 — 2026-11-07

Accuracy fixes found by comparing the report with a direct read of the rollout files.

- Weekly windows: `resets_at` values within 900 seconds form one window. The CLI
  reports the same reset with seconds-to-minutes of jitter across concurrent
  sessions; 1.x treated every distinct value as its own window and split one
  week into several partial rows. An early reset (hours or days away) still
  starts its own window. Samples whose `limit_id` is not `codex` (for example
  `premium`) no longer feed the weekly quota series.
- Timestamps: only files stamped with one identical outer timestamp, or events
  stamped more than an hour before their turn started, are re-timed to the turn
  start. 1.x also re-timed long single-turn sessions, which moved hours of usage
  onto the turn's first hour and left the following hours (and their account)
  with no usage.
- Prices: refreshed `prices.json` from the public pricing page (adds
  `gpt-6.1-terra` and `gpt-6.1-sol`). New `long_context_rule` in
  `prices.overrides.json` applies the documented 2x input/cache and 1.5x output
  rule for `gpt-5.6*` and `gpt-6*` when no explicit long column exists. Models
  missing from the table are now listed in `meta.unpriced_models` and warned
  about on stderr instead of being priced silently at the fallback model.
- Credits: new top-level `credits` object and per-window `credits_balance` with
  balance spending computed as the decrease of the running minimum, split at
  weekly used ≥ 100 %, possible top-ups, and `limit_id`,
  `rate_limit_reached_type` and `has_credits`/`unlimited` counts.
- Archives: `--extra-sessions` / `$USAGE_REPORT_EXTRA_SESSIONS` add session roots
  per account, including zstd-compressed `rollout-*.jsonl.zst`. A rollout found
  in several places is read once.
- `plan_type` values `plus`, `pro`, `prolite` and `promax` are carried through
  unchanged.
