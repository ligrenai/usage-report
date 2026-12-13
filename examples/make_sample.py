#!/usr/bin/env python3
"""Build a reproducible, entirely synthetic report with the real collector."""

import argparse
import json
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts import collect  # noqa: E402
import runs  # noqa: E402  # collect.py imports this top-level module


# Split each synthetic batch into requests below the long-context threshold.
# Cumulative rounding preserves the batch's exact cached and output totals.
def requests(ts, account, model, total, cached, output, tier):
    rows = []
    previous_cached = previous_output = 0
    for start in range(0, total, 100_000):
        end = min(start + 100_000, total)
        next_cached = round(cached * end / total)
        next_output = round(output * end / total)
        rows.append((ts, account, model, end - start,
                     next_cached - previous_cached, next_output - previous_output,
                     end - start, tier, 'sample', 'high'))
        previous_cached, previous_output = next_cached, next_output
    return rows


RECORDS = [row for batch in (
    requests('2026-09-10T03:00:00Z', 'personal', 'gpt-6-astra', 8_500_000, 7_000_000, 74_000, 'standard'),
    requests('2026-09-15T02:00:00Z', 'work', 'gpt-5.6-sol', 24_000_000, 20_000_000, 160_000, 'standard'),
    requests('2026-09-15T02:30:00Z', 'work', 'gpt-5.6-sol', 8_000_000, 7_000_000, 60_000, 'fast'),
    # gpt-6.3-astra grants 3x the Codex quota (prices.quota.json): raw API value vs quota-weighted draw.
    requests('2026-09-20T01:00:00Z', 'lab', 'gpt-6.3-astra', 9_000_000, 7_200_000, 90_000, 'standard'),
    requests('2026-09-22T06:00:00Z', 'lab', 'gpt-6.3-astra', 12_000_000, 10_000_000, 120_000, 'standard'),
) for row in batch]

# Five quota observations make each window eligible for collect.py's cycle
# calculation. Personal is partial and stale; work reaches a complete cycle.
QUOTA = {
    'personal': [('2026-09-08T03:00:00Z', 0), ('2026-09-09T03:00:00Z', 10),
                 ('2026-09-10T03:00:00Z', 20), ('2026-09-11T03:00:00Z', 32),
                 ('2026-09-11T09:00:00Z', 42)],
    'work': [('2026-09-12T01:00:00Z', 0), ('2026-09-14T01:00:00Z', 25),
             ('2026-09-15T02:00:00Z', 50), ('2026-09-17T01:00:00Z', 75),
             ('2026-09-18T10:00:00Z', 100)],
    # A partial window: 3x quota means the 6.3 astra work uses few weekly percentage points.
    'lab': [('2026-09-19T23:00:00Z', 0), ('2026-09-20T01:00:00Z', 4), ('2026-09-21T01:00:00Z', 6),
            ('2026-09-22T06:00:00Z', 9), ('2026-09-23T01:00:00Z', 12)],
}
RESETS = {'personal': '2026-09-15T00:00:00Z', 'work': '2026-09-19T00:00:00Z', 'lab': '2026-09-26T00:00:00Z'}


class SyntheticProvider:
    _parse_timestamp = staticmethod(runs.provider._parse_timestamp)
    _format_timestamp = staticmethod(runs.provider._format_timestamp)

    @staticmethod
    def parse_homes(specs):
        return dict(spec.split('=', 1) for spec in specs)

    @staticmethod
    def scan(homes, files=None, include_effort=False, quota_callback=None, extra_sessions=None, session_stats=None):
        records = [row if include_effort else row[:9] for row in RECORDS if row[1] in homes]
        if session_stats is not None:
            # One synthetic rollout per account and model.
            for account, model in sorted({(row[1], row[2]) for row in records}):
                session_stats.append({'account': account, 'session_id': f'sample-{account}-{model}',
                                      'rollout': f'rollout-sample-{account}-{model}.jsonl', 'archived': account == 'personal',
                                      'records': [row for row in records if row[1] == account and row[2] == model]})
        series = {}
        for account in homes:
            reset = int(collect.parse_ts(RESETS[account]).timestamp())
            series[account] = [(ts, pct, reset, '?') for ts, pct in QUOTA[account]]
            if quota_callback:
                for ts, pct in QUOTA[account]:
                    quota_callback(account, ts, {'secondary': {
                        'used_percent': pct, 'resets_at': reset, 'window_minutes': 10080}})
        return records, series


def make_sample():
    with tempfile.TemporaryDirectory() as directory:
        args = argparse.Namespace(provider='codex', prices=str(ROOT / 'prices.json'),
            subscription_prices=str(ROOT / 'prices.subscription.json'),
            tz=8, since='2026-09-08', until='2026-09-24', cycle_days=30,
            last_days=14, home=['work=<redacted>', 'personal=<redacted>', 'lab=<redacted>'],
            accounts_root=None, accounts=None, account_from=['work=2026-09-08'],
            complete_pct=95, min_samples=5, min_tokens=0, era_split=None,
            redact_homes=True, out=directory)
        with patch.dict(collect.PROVIDERS, {'codex': SyntheticProvider}), \
             patch.object(runs, 'provider', SyntheticProvider):
            sample = collect.collect(args)

    # Fix the displayed snapshot date so regeneration does not depend on today.
    sample['meta']['generated'] = '2026-09-25 08:00'
    sample['meta']['generated_utc'] = '2026-09-25T00:00Z'
    meta = sample['meta']
    keep = ('provider', 'generated', 'generated_utc', 'tz_offset_hours', 'accounts',
            'homes', 'plans', 'since', 'until', 'cycle_since', 'account_from',
            'long_context_threshold', 'prices', 'subscription_prices',
            'api_reference_prices', 'credits_per_api_usd', 'api_equivalent_basis',
            'complete_pct', 'service_tier_counts', 'quota_weights', 'sessions_total',
            'sessions_listed', 'price_aliases', 'windows', 'baseline_account', 'notes')
    sample['meta'] = {key: meta[key] for key in keep}
    return sample


if __name__ == '__main__':
    target = ROOT / 'examples' / 'usage.sample.json'
    target.write_text(json.dumps(make_sample(), indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
