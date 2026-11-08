"""v2 accounting fixes: synthetic fixtures only (no host homes, no real sessions)."""
import argparse
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.collect import collect, load_prices
from scripts.providers.codex import scan
from scripts.quota import cluster_resets, credit_usage, split_events
from tests.test_codex_provider import count, event, record, task_started, turn, write_rollout

ROOT = Path(__file__).resolve().parents[1]
WEEK = 10080


def limits(used, reset, slot='primary', plan='promax', balance=None, limit_id='codex'):
    value = {'window_minutes': WEEK, 'used_percent': used, 'resets_at': reset}
    out = {'limit_id': limit_id, 'plan_type': plan, slot: value}
    if slot == 'secondary':
        out['primary'] = {'window_minutes': 300, 'used_percent': 1, 'resets_at': reset - 3600}
    if balance is not None:
        out['credits'] = {'balance': str(balance), 'has_credits': balance > 0, 'unlimited': False}
    return out


def args_for(root, homes, **extra):
    a = argparse.Namespace(provider='codex', prices=str(ROOT / 'prices.json'),
                           subscription_prices=str(ROOT / 'prices.subscription.json'),
                           tz=0, since='2026-07-01', until='2026-07-31', last_days=14,
                           cycle_days=None, home=homes, accounts_root=None, accounts=None,
                           account_from=None, min_samples=1, min_tokens=0,
                           complete_pct=95, era_split=None, redact_homes=True,
                           out=str(root / 'out'), windows=5, baseline_account=None, extra_sessions=None)
    vars(a).update(extra)
    return a


class RetimeTests(unittest.TestCase):
    # REGRESSION (v2): a single long turn whose events run for hours after its start kept
    # being re-timed onto the turn start, moving hours of usage to one hour (v1 showed
    # 0 USD for the following hours).
    def test_long_turn_keeps_event_timestamps(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / 'h'
            rows = [task_started('2026-07-01T00:00:00Z', 't1', '2026-07-01T00:00:00Z'),
                    turn('2026-07-01T00:00:01Z', 'gpt-5.6-sol')]
            for hour in range(1, 6):
                rows.append(record(f'2026-07-01T0{hour}:30:00Z', 1000, 0, 10, response_id=f'r{hour}'))
            write_rollout(home, 'rollout-long.jsonl', rows)
            recs, _ = scan({'a': str(home)})
            self.assertEqual([r[0][:13] for r in recs], [f'2026-07-01T0{h}' for h in range(1, 6)])

    def test_identically_stamped_file_is_still_retimed(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / 'h'
            outer, started = '2026-07-01T00:00:00Z', '2026-07-01T05:00:00Z'
            write_rollout(home, 'rollout-stale.jsonl', [
                task_started(outer, 't1', started), turn(outer, 'gpt-5.6-sol'),
                record(outer, 100, 0, 5, response_id='x')])
            recs, _ = scan({'a': str(home)})
            self.assertEqual(recs[0][0], '2026-07-01T05:00:00Z')


class ArchiveTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('zstd'), 'zstd binary not installed')
    def test_zst_extra_root_is_read_and_live_copy_wins(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / 'h'; archive = Path(temp) / 'archive'
            write_rollout(home, 'rollout-live.jsonl', [turn('2026-07-01T00:00:00Z', 'gpt-5.6-sol'),
                                                       record('2026-07-01T00:01:00Z', 10, 0, 1, response_id='live')])
            write_rollout(archive, 'rollout-old.jsonl', [turn('2026-07-01T00:00:00Z', 'gpt-5.6-sol'),
                                                         record('2026-07-01T00:02:00Z', 20, 0, 2, response_id='old')])
            # the same rollout name archived and live: read once
            write_rollout(archive, 'rollout-live.jsonl', [turn('2026-07-01T00:00:00Z', 'gpt-5.6-sol'),
                                                          record('2026-07-01T00:03:00Z', 99, 0, 9, response_id='dup')])
            for name in ('rollout-old.jsonl', 'rollout-live.jsonl'):
                src = archive / 'sessions' / '2026' / '07' / '01' / name
                subprocess.run(['zstd', '-q', '--long=27', '--rm', str(src)], check=True)
            recs, _ = scan({'a': str(home)}, extra_sessions={'a': [str(archive / 'sessions')]})
            self.assertEqual(sorted(r[3] for r in recs), [10, 20])

    @unittest.skipUnless(shutil.which('zstd'), 'zstd binary not installed')
    def test_rollout_archived_after_discovery_is_read_from_archive(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / 'h'; archive = Path(temp) / 'archive' / 'sessions'
            write_rollout(home, 'rollout-moved.jsonl', [turn('2026-07-01T00:00:00Z', 'gpt-5.6-sol'),
                                                        record('2026-07-01T00:01:00Z', 30, 0, 3, response_id='moved')])
            live = home / 'sessions' / '2026' / '07' / '01' / 'rollout-moved.jsonl'
            dst = archive / '2026' / '07' / '01'; dst.mkdir(parents=True)
            # discovered while live, then archived (zstd, original removed) before it is read
            subprocess.run(['zstd', '-q', '--long=27', '--rm', str(live), '-o', str(dst / 'rollout-moved.jsonl.zst')], check=True)
            recs, _ = scan({'a': str(home)}, files={'a': [str(live)]}, extra_sessions={'a': [str(archive)]})
            self.assertEqual([r[3] for r in recs], [30])

    def test_extra_root_outside_is_rejected_for_symlink(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / 'h'; archive = Path(temp) / 'archive' / 'sessions' / '2026' / '07' / '01'
            write_rollout(home, 'rollout-a.jsonl', [record('2026-07-01T00:00:00Z', 1, 0, 1)])
            archive.mkdir(parents=True)
            target = Path(temp) / 'elsewhere.jsonl'; target.write_text('{}\n')
            (archive / 'rollout-b.jsonl').symlink_to(target)
            with self.assertRaises(ValueError):
                scan({'a': str(home)}, extra_sessions={'a': [str(Path(temp) / 'archive' / 'sessions')]})


class QuotaHelperTests(unittest.TestCase):
    def test_cluster_resets_merges_jitter_and_keeps_early_reset(self):
        base = 1783382400
        mapping = cluster_resets([base, base + 3, base + 54, base, base + 4 * 3600, base + 4 * 3600 + 20])
        self.assertEqual({mapping[base], mapping[base + 3], mapping[base + 54]}, {base})
        self.assertEqual(mapping[base + 4 * 3600 + 20], base + 4 * 3600)

    def test_credit_usage_running_minimum_ignores_stale_reports(self):
        obs = [('t1', 100.0, 0), ('t2', 90.0, 50), ('t3', 100.0, 50), ('t4', 80.0, 100), ('t5', 90.0, 100), ('t6', 70.0, 100)]
        result = credit_usage(obs)
        self.assertEqual(result['spent'], 30.0)          # a raw drop sum would give 50
        self.assertEqual(result['spent_at_or_over_100'], 20.0)
        self.assertEqual(result['spent_below_100'], 10.0)
        self.assertEqual(result['possible_topups'], [])

    def test_credit_usage_topup_and_stale_pre_topup_balance(self):
        # 50 -> 40 spent 10; top-up to 140; an older session still reports 40 (stale); then 130 spent 10
        result = credit_usage([('t1', 50.0, 100), ('t2', 40.0, 100), ('t3', 140.0, 100), ('t4', 40.0, 100), ('t5', 130.0, 100)])
        self.assertEqual(result['spent'], 20.0)
        self.assertEqual(result['possible_topups'], [{'at_utc': 't3', 'amount': 100.0}])

    def test_split_events_by_window(self):
        events = credit_usage([('a', 10.0, 0), ('b', 8.0, 0), ('c', 5.0, 100), ('d', 4.0, 100)])['events']
        self.assertEqual(split_events(events, 'a', 'c'), {'spent': 2.0, 'spent_at_or_over_100': 0, 'spent_below_100': 2.0})
        self.assertEqual(split_events(events, 'c'), {'spent': 4.0, 'spent_at_or_over_100': 4.0, 'spent_below_100': 0.0})


class CollectV2Tests(unittest.TestCase):
    def promax_and_plus(self, root):
        base = 1783382400  # 2026-07-07T00:00:00Z
        homes = []
        for account, slot, plan in (('m', 'primary', 'promax'), ('p', 'secondary', 'plus')):
            home = root / account; homes.append(f'{account}={home}')
            rows = [turn('2026-07-01T00:00:00Z', 'gpt-5.6-sol')]
            # one window reported with jittered resets_at, then exhausted, then an early reset
            for minute, (used, reset, balance) in enumerate([(0, base, 500), (40, base + 7, 500), (100, base + 30, 480),
                                                              (100, base + 2, 490), (100, base + 30, 450),
                                                              (0, base + 6 * 3600, 450), (30, base + 6 * 3600 + 5, 450)]):
                stamp = f'2026-07-01T00:{minute:02}:00Z'
                rows.append(count(stamp, {}, {}, rate_limits=limits(used, reset, slot, plan, balance)))
                rows.append(record(stamp, 1000, 0, 100, response_id=f'{account}-{minute}'))
            # a premium meter sample must not form a Codex weekly window
            rows.append(count('2026-07-01T00:30:00Z', {}, {}, rate_limits={'limit_id': 'premium', 'plan_type': plan}))
            write_rollout(home, 'rollout-w.jsonl', rows)
        return homes

    def test_weekly_window_in_either_slot_with_jitter_credits_and_plan(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            out = collect(args_for(root, self.promax_and_plus(root)))
            for account, plan in (('m', 'promax'), ('p', 'plus')):
                windows = [w for w in out['weekly_windows'] if w['account'] == account]
                self.assertEqual(len(windows), 2, account)
                self.assertEqual({w['plan'] for w in windows}, {plan})
                first = windows[0]
                self.assertEqual((first['start_pct'], first['peak_pct']), (0, 100))
                self.assertEqual(first['credits_balance']['spent'], 50.0)   # 500 -> 450 by running minimum
                self.assertEqual(first['credits_balance']['spent_at_or_over_100'], 50.0)
                self.assertGreater(first['over_limit']['input'], 0)
                summary = out['credits'][account]
                self.assertEqual(summary['spent'], 50.0)
                self.assertEqual(summary['limit_id_counts'], {'codex': 7, 'premium': 1})
            self.assertEqual(out['meta']['plans'], {'m': 'promax', 'p': 'plus'})

    def test_unpriced_model_is_reported(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); home = root / 'u'
            write_rollout(home, 'rollout-u.jsonl', [turn('2026-07-01T00:00:00Z', 'model-not-on-price-page'),
                                                    record('2026-07-01T00:01:00Z', 1000, 0, 10, response_id='u1')])
            out = collect(args_for(root, [f'u={home}']))
            self.assertEqual(out['meta']['unpriced_models']['model-not-on-price-page']['requests'], 1)
            self.assertEqual(out['meta']['unpriced_models']['model-not-on-price-page']['output'], 10)

    def test_long_context_rule_fills_missing_long_column(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'prices.json').write_text(json.dumps({'long_context_threshold': 272000, 'fallback_model': 'gpt-9-x',
                'models': {'gpt-9-x': {'short': {'input': 1.0, 'cached': 0.05, 'cache_write': 1.25, 'output': 5.0}},
                           'other': {'short': {'input': 1.0, 'cached': 0.1, 'output': 2.0}}}}))
            (root / 'prices.overrides.json').write_text(json.dumps({'models': {}, 'long_context_rule': {
                'applies_to_prefixes': ['gpt-9'], 'multipliers': {'input': 2, 'cached': 2, 'cache_write': 2, 'output': 1.5}}}))
            prices = load_prices(str(root / 'prices.json'))
            self.assertEqual(prices['models']['gpt-9-x']['long'], {'input': 2.0, 'cached': 0.1, 'cache_write': 2.5, 'output': 7.5})
            self.assertNotIn('long', prices['models']['other'])


if __name__ == '__main__':
    unittest.main()
