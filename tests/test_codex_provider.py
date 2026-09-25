import json
import argparse
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from scripts.providers.codex import scan
from scripts.collect import collect, current_by_account, capacity_from_account_dates


def event(timestamp, payload, event_type='event_msg'):
    return {'timestamp': timestamp, 'type': event_type, 'payload': payload}


def turn(timestamp, model):
    return event(timestamp, {'model': model}, 'turn_context')


def task_started(timestamp, turn_id, started_at):
    started = datetime.fromisoformat(started_at.replace('Z', '+00:00'))
    payload = {
        'type': 'task_started',
        'turn_id': turn_id,
        'started_at': int(started.timestamp()),
    }
    return event(timestamp, payload)


def count(timestamp, total, last, model=None, rate_limits=None):
    payload = {
        'type': 'token_count',
        'info': {'total_token_usage': total, 'last_token_usage': last},
    }
    if model:
        payload['model'] = model
    if rate_limits:
        payload['rate_limits'] = rate_limits
    return event(timestamp, payload)


def record(timestamp, input_tokens, cached, output, response_id=None, service_tier=None):
    payload = {'usage': {
        'input_tokens': input_tokens,
        'cached_input_tokens': cached,
        'output_tokens': output,
    }}
    if response_id:
        payload['response_id'] = response_id
    if service_tier:
        payload['service_tier'] = service_tier
    return event(timestamp, payload, 'token_usage_record')


def settings(timestamp, service_tier):
    return event(timestamp, {'type': 'thread_settings_applied', 'thread_settings': {'service_tier': service_tier}})


def session_meta(timestamp='2026-07-01T00:00:00Z', forked_from_id=None,
                 session_id=None, meta_id=None):
    payload = {'timestamp': timestamp}
    if forked_from_id:
        payload['forked_from_id'] = forked_from_id
    if session_id:
        payload['session_id'] = session_id
    if meta_id:
        payload['id'] = meta_id
    return event(timestamp, payload, 'session_meta')


def write_rollout(home, name, rows):
    path = Path(home) / 'sessions' / '2026' / '07' / '01' / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('\n'.join(json.dumps(row) for row in rows) + '\n')


class CodexProviderTests(unittest.TestCase):
    def test_capacity_respects_account_from_in_collector_zone(self):
        windows = {'work': [{'first_sample_time': '2026-09-07T15:59:00Z'},
                            {'first_sample_time': '2026-09-07T16:00:00Z'}],
                   'personal': [{'first_sample_time': '2026-07-01T00:00:00Z'}]}
        selected = capacity_from_account_dates(windows, {'work': '2026-09-08'}, 8)
        self.assertEqual(selected['work'], windows['work'][1:])
        self.assertEqual(selected['personal'], windows['personal'])

    def test_scan_rejects_symlinked_rollout_and_external_file(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / 'home'
            outside = Path(temp) / 'outside.jsonl'
            outside.write_text(json.dumps(record('2026-07-01T00:00:00Z', 1, 0, 1)) + '\n')
            path = home / 'sessions' / '2026' / '07' / '01' / 'rollout-link.jsonl'
            path.parent.mkdir(parents=True)
            path.symlink_to(outside)
            with self.assertRaises(ValueError):
                scan({'test': str(home)})
            with self.assertRaises(ValueError):
                scan({'test': str(home)}, files={'test': [str(outside)]})
            internal = path.parent / 'rollout-inside.jsonl'
            internal.write_text(outside.read_text())
            path.unlink()
            path.symlink_to(internal)
            with self.assertRaises(ValueError):
                scan({'test': str(home)})

    def test_scan_rejects_sessions_symlink_to_external_directory(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / 'home'
            external_home = Path(temp) / 'external'
            write_rollout(external_home, 'rollout-outside.jsonl', [
                record('2026-07-01T00:00:00Z', 1, 0, 1)])
            home.mkdir()
            (home / 'sessions').symlink_to(external_home / 'sessions', target_is_directory=True)
            with self.assertRaises(ValueError):
                scan({'test': str(home)})

    def test_regular_rollout_keeps_collect_fixture_output(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / 'home'
            write_rollout(home, 'rollout-test.jsonl', [
                turn('2026-07-01T00:00:00Z', 'gpt-5.6-sol'),
                record('2026-07-01T00:00:01Z', 100, 20, 10, 'response-1'),
            ])
            root = Path(__file__).resolve().parents[1]
            args = argparse.Namespace(provider='codex', prices=str(root / 'prices.json'),
                subscription_prices=str(root / 'prices.subscription.json'), tz=0,
                since='2026-07-01', until='2026-07-01', last_days=14, cycle_days=30,
                home=['test=' + str(home)], accounts_root=None, accounts=None,
                account_from=None, min_samples=20, min_tokens=20_000_000,
                complete_pct=95.0, era_split=None, redact_homes=True, out=str(Path(temp) / 'out'))
            report = collect(args)
            bucket = report['daily']['2026-07-01']['test']['gpt-5.6-sol']
            self.assertEqual(report['meta']['service_tier_counts'], {'unknown': 1})
            self.assertEqual((bucket['input'], bucket['cached'], bucket['output'],
                              bucket['requests'], bucket['usd']), (100, 20, 10, 1, 0.000528))
            self.assertEqual(report['hourly']['2026-07-01T00:00Z']['test']['gpt-5.6-sol'], bucket)
            self.assertEqual(report['cycles'], [])
            self.assertEqual(report['current']['test']['last_record_utc'], '2026-07-01T00:00:01Z')
            self.assertIsNone(report['current']['test']['weekly_used_percent'])
            self.assertEqual(report['capacity']['test'], [])

    def test_current_uses_latest_local_sample_outside_report_dates(self):
        homes = {'a': '/unused', 'b': '/unused'}
        records = [('2026-09-01T01:00:00Z', 'a'), ('2026-09-20T03:00:00Z', 'a')]
        series = {'a': [('2026-09-01T00:00:00Z', 70, 1789000000, '?'),
                        ('2026-09-20T02:00:00Z', 12, 1790000400, '?')]}
        cycles = [{'account': 'a'}, {'account': 'a'}]
        current = current_by_account(homes, records, series, cycles)
        self.assertEqual(current['a']['weekly_used_percent'], 12)
        self.assertEqual(current['a']['last_record_utc'], '2026-09-20T03:00:00Z')
        self.assertEqual(current['a']['cycles_in_period'], 2)
        self.assertIsNone(current['b']['weekly_resets_at_utc'])

    def scan_rows(self, rows):
        with tempfile.TemporaryDirectory() as temp:
            write_rollout(temp, 'rollout-test.jsonl', rows)
            records, _ = scan({'test': temp})
            return records

    def scan_files(self, files):
        with tempfile.TemporaryDirectory() as temp:
            for name, rows in files:
                write_rollout(temp, name, rows)
            records, _ = scan({'test': temp})
            return records

    def scan_rows_with_series(self, rows):
        with tempfile.TemporaryDirectory() as temp:
            write_rollout(temp, 'rollout-test.jsonl', rows)
            return scan({'test': temp})

    def test_first_legacy_snapshot_does_not_recount_fork_baseline(self):
        rows = [
            turn('2026-07-01T00:00:00Z', 'gpt-5.6-sol'),
            count('2026-07-01T00:00:01Z',
                  {'input_tokens': 1000, 'cached_input_tokens': 900, 'output_tokens': 10},
                  {'input_tokens': 0, 'cached_input_tokens': 0, 'output_tokens': 0}),
            count('2026-07-01T00:00:02Z',
                  {'input_tokens': 1200, 'cached_input_tokens': 1100, 'output_tokens': 20},
                  {'input_tokens': 200, 'cached_input_tokens': 200, 'output_tokens': 10}),
        ]
        records = self.scan_rows(rows)
        self.assertEqual([(r[3], r[4], r[5]) for r in records], [(200, 200, 10)])

    def test_first_legacy_snapshot_keeps_current_usage_on_top_of_baseline(self):
        rows = [
            turn('2026-07-01T00:00:00Z', 'gpt-5.6-sol'),
            count('2026-07-01T00:00:01Z',
                  {'input_tokens': 1100, 'cached_input_tokens': 1000, 'output_tokens': 15},
                  {'input_tokens': 100, 'cached_input_tokens': 100, 'output_tokens': 5}),
            count('2026-07-01T00:00:02Z',
                  {'input_tokens': 1200, 'cached_input_tokens': 1100, 'output_tokens': 25},
                  {'input_tokens': 100, 'cached_input_tokens': 100, 'output_tokens': 10}),
        ]
        records = self.scan_rows(rows)
        self.assertEqual([(r[3], r[4], r[5]) for r in records], [(100, 100, 5), (100, 100, 10)])

    def test_mixed_format_keeps_legacy_history_and_avoids_overlap(self):
        rows = [
            turn('2026-07-01T00:00:00Z', 'gpt-5.6-sol'),
            count('2026-07-01T00:00:01Z',
                  {'input_tokens': 100, 'cached_input_tokens': 90, 'output_tokens': 5},
                  {'input_tokens': 100, 'cached_input_tokens': 90, 'output_tokens': 5}),
            count('2026-07-01T00:00:02Z',
                  {'input_tokens': 150, 'cached_input_tokens': 140, 'output_tokens': 8},
                  {'input_tokens': 50, 'cached_input_tokens': 50, 'output_tokens': 3}),
            record('2026-07-01T00:00:03Z', 30, 20, 2),
            count('2026-07-01T00:00:04Z',
                  {'input_tokens': 180, 'cached_input_tokens': 160, 'output_tokens': 10},
                  {'input_tokens': 30, 'cached_input_tokens': 20, 'output_tokens': 2}),
        ]
        records = self.scan_rows(rows)
        self.assertEqual([(r[3], r[4], r[5]) for r in records], [(100, 90, 5), (50, 50, 3), (30, 20, 2)])

    def test_forked_mixed_format_ignores_replayed_legacy_history(self):
        rows = [
            session_meta(forked_from_id='parent-session'),
            turn('2026-07-01T00:00:00Z', 'gpt-5.6-sol'),
            count('2026-07-01T00:00:01Z',
                  {'input_tokens': 1000000, 'cached_input_tokens': 900000, 'output_tokens': 1000},
                  {'input_tokens': 0, 'cached_input_tokens': 0, 'output_tokens': 0}),
            record('2026-07-01T00:00:02Z', 300, 200, 4),
            count('2026-07-01T00:00:03Z',
                  {'input_tokens': 1000300, 'cached_input_tokens': 900200, 'output_tokens': 1004},
                  {'input_tokens': 300, 'cached_input_tokens': 200, 'output_tokens': 4}),
        ]
        records = self.scan_rows(rows)
        self.assertEqual([(r[3], r[4], r[5]) for r in records], [(300, 200, 4)])

    def test_model_context_is_updated_for_later_turns(self):
        rows = [
            turn('2026-07-01T00:00:00Z', 'gpt-5.6-sol'),
            record('2026-07-01T00:00:01Z', 100, 90, 5),
            turn('2026-07-01T00:00:02Z', 'gpt-6-astra'),
            record('2026-07-01T00:00:03Z', 200, 180, 6),
        ]
        records = self.scan_rows(rows)
        self.assertEqual([r[2] for r in records], ['gpt-5.6-sol', 'gpt-6-astra'])

    def test_service_tier_is_inferred_from_settings_and_priority_is_fast(self):
        records = self.scan_rows([
            turn('2026-07-01T00:00:00Z', 'gpt-5.6-sol'),
            settings('2026-07-01T00:00:01Z', 'priority'),
            record('2026-07-01T00:00:02Z', 100, 90, 5),
            settings('2026-07-01T00:00:03Z', 'default'),
            record('2026-07-01T00:00:04Z', 200, 180, 6),
        ])
        self.assertEqual([(r[7], r[8]) for r in records], [('fast', 'timeline'), ('standard', 'timeline')])

    def test_direct_service_tier_wins_over_timeline(self):
        records = self.scan_rows([
            turn('2026-07-01T00:00:00Z', 'gpt-5.6-sol'),
            settings('2026-07-01T00:00:01Z', 'default'),
            record('2026-07-01T00:00:02Z', 100, 90, 5, service_tier='priority'),
        ])
        self.assertEqual((records[0][7], records[0][8]), ('fast', 'direct'))

    def test_identical_legacy_segments_from_fork_siblings_are_counted_once(self):
        def rows():
            return [
                session_meta(forked_from_id='parent-session'),
                turn('2026-07-01T00:00:00Z', 'gpt-5.6-sol'),
                settings('2026-07-01T00:00:00Z', 'priority'),
                count('2026-07-01T00:00:01Z',
                      {'input_tokens': 100, 'cached_input_tokens': 90, 'output_tokens': 5},
                      {'input_tokens': 100, 'cached_input_tokens': 90, 'output_tokens': 5}),
                count('2026-07-01T00:00:02Z',
                      {'input_tokens': 150, 'cached_input_tokens': 130, 'output_tokens': 8},
                      {'input_tokens': 50, 'cached_input_tokens': 40, 'output_tokens': 3}),
            ]
        records = self.scan_files([('rollout-child-a.jsonl', rows()), ('rollout-child-b.jsonl', rows())])
        self.assertEqual([(r[3], r[4], r[5]) for r in records], [(100, 90, 5), (50, 40, 3)])
        self.assertEqual({r[2] for r in records}, {'gpt-5.6-sol'})

    def test_duplicate_response_ids_across_fork_logs_are_counted_once(self):
        parent_rows = [
            turn('2026-07-01T00:00:00Z', 'gpt-5.6-sol'),
            record('2026-07-01T00:00:01Z', 100, 90, 5, response_id='resp-shared'),
        ]
        child_rows = [
            session_meta(forked_from_id='parent-session'),
            turn('2026-07-01T00:01:00Z', 'gpt-5.6-sol'),
            record('2026-07-01T00:01:01Z', 100, 90, 5, response_id='resp-shared'),
            record('2026-07-01T00:01:02Z', 200, 180, 6, response_id='resp-child-only'),
        ]
        records = self.scan_files([
            ('rollout-parent.jsonl', parent_rows),
            ('rollout-child.jsonl', child_rows),
        ])
        self.assertEqual([(r[3], r[4], r[5]) for r in records], [(100, 90, 5), (200, 180, 6)])

    def test_forked_legacy_history_is_trimmed_but_child_suffix_is_kept(self):
        parent_rows = [
            session_meta(session_id='parent-session', meta_id='parent-session'),
            turn('2026-07-01T00:00:00Z', 'gpt-5.6-sol'),
            count('2026-07-01T00:00:01Z',
                  {'input_tokens': 100, 'cached_input_tokens': 90, 'output_tokens': 5},
                  {'input_tokens': 100, 'cached_input_tokens': 90, 'output_tokens': 5}),
            count('2026-07-01T00:00:02Z',
                  {'input_tokens': 150, 'cached_input_tokens': 140, 'output_tokens': 8},
                  {'input_tokens': 50, 'cached_input_tokens': 50, 'output_tokens': 3}),
        ]
        child_rows = [
            session_meta(forked_from_id='parent-session',
                         session_id='parent-session', meta_id='child-session'),
            turn('2026-07-01T00:01:00Z', 'gpt-5.6-sol'),
            count('2026-07-01T00:01:01Z',
                  {'input_tokens': 100, 'cached_input_tokens': 90, 'output_tokens': 5},
                  {'input_tokens': 100, 'cached_input_tokens': 90, 'output_tokens': 5}),
            count('2026-07-01T00:01:02Z',
                  {'input_tokens': 150, 'cached_input_tokens': 140, 'output_tokens': 8},
                  {'input_tokens': 50, 'cached_input_tokens': 50, 'output_tokens': 3}),
            # Codex can append the copied parent metadata after the child metadata.
            session_meta(session_id='parent-session', meta_id='parent-session'),
            count('2026-07-01T00:01:03Z',
                  {'input_tokens': 180, 'cached_input_tokens': 160, 'output_tokens': 10},
                  {'input_tokens': 30, 'cached_input_tokens': 20, 'output_tokens': 2}),
        ]
        records = self.scan_files([
            ('rollout-parent.jsonl', parent_rows),
            ('rollout-child.jsonl', child_rows),
        ])
        self.assertEqual([(r[3], r[4], r[5]) for r in records], [
            (100, 90, 5), (50, 50, 3), (30, 20, 2),
        ])

    def test_forked_legacy_slice_from_parent_middle_is_trimmed(self):
        parent_rows = [
            session_meta(session_id='parent-session', meta_id='parent-session'),
            turn('2026-07-01T00:00:00Z', 'gpt-5.6-sol'),
            count('2026-07-01T00:00:01Z',
                  {'input_tokens': 100, 'cached_input_tokens': 90, 'output_tokens': 5},
                  {'input_tokens': 100, 'cached_input_tokens': 90, 'output_tokens': 5}),
            count('2026-07-01T00:00:02Z',
                  {'input_tokens': 150, 'cached_input_tokens': 140, 'output_tokens': 8},
                  {'input_tokens': 50, 'cached_input_tokens': 50, 'output_tokens': 3}),
            count('2026-07-01T00:00:03Z',
                  {'input_tokens': 210, 'cached_input_tokens': 195, 'output_tokens': 12},
                  {'input_tokens': 60, 'cached_input_tokens': 55, 'output_tokens': 4}),
        ]
        child_rows = [
            session_meta(forked_from_id='parent-session',
                         session_id='parent-session', meta_id='child-session'),
            turn('2026-07-01T00:01:00Z', 'gpt-5.6-sol'),
            # The fork starts at the parent's second legacy event.
            count('2026-07-01T00:01:01Z',
                  {'input_tokens': 150, 'cached_input_tokens': 140, 'output_tokens': 8},
                  {'input_tokens': 50, 'cached_input_tokens': 50, 'output_tokens': 3}),
            count('2026-07-01T00:01:02Z',
                  {'input_tokens': 210, 'cached_input_tokens': 195, 'output_tokens': 12},
                  {'input_tokens': 60, 'cached_input_tokens': 55, 'output_tokens': 4}),
            count('2026-07-01T00:01:03Z',
                  {'input_tokens': 240, 'cached_input_tokens': 220, 'output_tokens': 15},
                  {'input_tokens': 30, 'cached_input_tokens': 25, 'output_tokens': 3}),
        ]
        records = self.scan_files([
            ('rollout-parent.jsonl', parent_rows),
            ('rollout-child.jsonl', child_rows),
        ])
        self.assertEqual([(r[3], r[4], r[5]) for r in records], [
            (100, 90, 5), (50, 50, 3), (60, 55, 4), (30, 25, 3),
        ])

    def test_multi_turn_legacy_session_keeps_outer_event_timestamps(self):
        rate_limits = {
            'primary': {
                'used_percent': 42,
                'window_minutes': 10080,
                'resets_at': 1789594394,
            },
        }
        records, series = self.scan_rows_with_series([
            task_started('2026-07-01T00:00:00Z', 'turn-1', '2026-07-01T00:00:00Z'),
            count('2026-07-01T00:00:01Z',
                  {'input_tokens': 100, 'cached_input_tokens': 90, 'output_tokens': 5},
                  {'input_tokens': 100, 'cached_input_tokens': 90, 'output_tokens': 5}),
            task_started('2026-07-01T01:00:00Z', 'turn-2', '2026-07-01T01:00:00Z'),
            count('2026-07-02T04:00:00Z',
                  {'input_tokens': 180, 'cached_input_tokens': 160, 'output_tokens': 8},
                  {'input_tokens': 80, 'cached_input_tokens': 70, 'output_tokens': 3},
                  rate_limits=rate_limits),
        ])
        self.assertEqual(records[-1][0], '2026-07-02T04:00:00Z')
        self.assertEqual(series['test'][0][0], '2026-07-02T04:00:00Z')

    def test_forked_quota_sample_keeps_outer_timestamp(self):
        outer = '2026-07-02T04:00:00Z'
        started = '2026-07-01T00:00:00Z'
        rate_limits = {
            'primary': {
                'used_percent': 0,
                'window_minutes': 10080,
                'resets_at': 1789594394,
            },
        }
        records, series = self.scan_rows_with_series([
            session_meta(forked_from_id='parent-session'),
            task_started(outer, 'turn-1', started),
            count(outer,
                  {'input_tokens': 100, 'cached_input_tokens': 90, 'output_tokens': 5},
                  {'input_tokens': 100, 'cached_input_tokens': 90, 'output_tokens': 5},
                  rate_limits=rate_limits),
        ])
        self.assertEqual(records[0][0], started)
        self.assertEqual(series['test'][0][0], outer)

    def test_stale_subagent_timestamp_uses_task_start_for_tokens_and_quota(self):
        outer = '2026-09-10T05:11:47Z'
        started = '2026-09-11T01:42:26Z'
        rate_limits = {
            'primary': {
                'used_percent': 73,
                'window_minutes': 10080,
                'resets_at': 1789594394,
            },
        }
        records, series = self.scan_rows_with_series([
            task_started(outer, 'turn-1', started),
            event(outer, {'turn_id': 'turn-1', 'model': 'gpt-5.6-luna'}, 'turn_context'),
            record(outer, 100, 90, 5),
            count(outer,
                  {'input_tokens': 100, 'cached_input_tokens': 90, 'output_tokens': 5},
                  {'input_tokens': 100, 'cached_input_tokens': 90, 'output_tokens': 5},
                  rate_limits=rate_limits),
        ])
        self.assertEqual(records[0][0], started)
        self.assertEqual(series['test'][0][0], started)


if __name__ == '__main__':
    unittest.main()
