# Changelog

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
