"""Weekly accounting fixtures; no provider calls or host homes."""
import argparse
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from datetime import datetime, timezone, timedelta

from scripts import render, runs
from scripts.collect import load_prices

from scripts.collect import collect
from tests.test_codex_provider import count, record, turn, write_rollout

ROOT = Path(__file__).resolve().parents[1]


class WeeklyWindowTests(unittest.TestCase):
    def report(self, root, *, balances=False, flag=False, sparse=False, windows=2, balance_values=None, dates=None, **options):
        homes = []
        for account, multiplier in (('a', 1), ('b', 2)):
            home = root / account
            homes.append(f'{account}={home}')
            rows = []
            for date in dates or ('2026-07-01', '2026-07-08', '2026-07-15'):
                day = int(date[-2:])
                reset = int((datetime.fromisoformat(date).replace(tzinfo=timezone.utc) + timedelta(days=6)).timestamp())
                rows.append(turn(f'{date}T00:00:00Z', 'gpt-5.6-sol'))
                values = (0, 20, 40, 60, 100, 100, 100)
                if sparse and day == 15: values = (0, 20)
                for index, used in enumerate(values):
                    stamp = f'{date}T00:{index:02}:00Z'
                    limits = {'secondary': {'window_minutes': 10080,
                                           'used_percent': 80 if flag and index >= 4 else used,
                                           'resets_at': reset}, 'plan_type': 'pro' if account == 'a' else 'plus'}
                    if balances and index >= 4:
                        limits['credits'] = {'balance': str(balance_values[index - 4] if balance_values else 100 - (index - 4) * 10)}
                    if flag and index >= 4:
                        limits['rateLimitReachedType'] = 'rate_limit_reached'
                    rows.append(count(stamp, {}, {}, rate_limits=limits))
                    if index:
                        rows.append(record(stamp, multiplier * 1_000_000, 0, multiplier * 1000,
                                           response_id=f'{account}-{date}-{index}'))
            write_rollout(home, 'rollout-weekly.jsonl', rows)
        args = argparse.Namespace(provider='codex', prices=str(ROOT / 'prices.json'),
                                  subscription_prices=str(ROOT / 'prices.subscription.json'),
                                  tz=8, since='2026-07-01', until='2026-07-31', last_days=14,
                                  cycle_days=30, home=homes, accounts_root=None, accounts=None,
                                  account_from=None, min_samples=5, min_tokens=0,
                                  complete_pct=95, era_split=None, redact_homes=True,
                                  out=str(root / 'out'), windows=windows, baseline_account='a')
        vars(args).update(options)
        if windows is None: del args.windows
        return collect(args)

    def test_last_two_windows_and_baseline_ratio(self):
        with tempfile.TemporaryDirectory() as temp:
            result = self.report(Path(temp))
            for account in ('a', 'b'):
                selected = [w for w in result['weekly_windows'] if w['account'] == account]
                self.assertEqual([w['first_sample_time'][8:10] for w in selected], ['08', '15'])
                self.assertEqual([w['plan'] for w in selected], ['pro' if account == 'a' else 'plus'] * 2)
            comparison = [c for c in result['account_comparison'] if c['account'] == 'b']
            self.assertEqual([c['ratios_to_baseline'] for c in comparison],
                             [{'input': 2.0, 'output': 2.0, 'usd': 2.0}] * 2)

    def test_exhaustion_split_excludes_over_limit_from_per_percent(self):
        with tempfile.TemporaryDirectory() as temp:
            result = self.report(Path(temp))
            window = result['weekly_windows'][0]
            self.assertEqual(window['quota_funded']['input'], 4_000_000)
            self.assertEqual(window['over_limit']['input'], 2_000_000)
            self.assertEqual(window['per_1_percent']['input'], 40_000)
            self.assertEqual(window['per_1_percent']['usd'], 0.3212)
            self.assertEqual(result['cycles'][0]['input'], 4_000_000)
            self.assertEqual(result['summary']['per_model_full_window']['gpt-5.6-sol']['avg_input_per_window'], 6_000_000)
            self.assertEqual([w['over_limit_records'] for w in result['capacity']['a']], [2, 2, 2])
            self.assertEqual(result['capacity']['a'][0]['by_model_effort'][0]['input'], 4_000_000)

    def test_credit_balance_delta_and_missing_balance_reason(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with_balance = self.report(root / 'balance', balances=True)
            without = self.report(root / 'missing')
            self.assertEqual(with_balance['weekly_windows'][0]['purchased_credits_used'], 20)
            self.assertEqual(with_balance['weekly_windows'][0]['first_over_limit_balance'], 100)
            self.assertEqual(with_balance['weekly_windows'][0]['last_over_limit_balance'], 80)
            self.assertIsNone(without['weekly_windows'][0]['purchased_credits_used'])
            self.assertEqual(without['weekly_windows'][0]['purchased_credits_reason'],
                             'fewer than two over-limit balance observations')
            for label, values, reason in (
                ('topup', (100, 110, 120), 'balance increased; purchases obscure spending'),
                ('invalid', ('bad', 'bad', 'bad'), 'fewer than two over-limit balance observations'),
            ):
                with self.subTest(label=label):
                    result = self.report(root / label, balances=True, balance_values=values)
                    self.assertIsNone(result['weekly_windows'][0]['purchased_credits_used'])
                    self.assertEqual(result['weekly_windows'][0]['purchased_credits_reason'], reason)

    def test_reached_flag_splits_before_one_hundred_percent(self):
        with tempfile.TemporaryDirectory() as temp:
            result = self.report(Path(temp), flag=True, balances=True)
            window = result['weekly_windows'][0]
            self.assertEqual(window['peak_pct'], 80)
            self.assertEqual(window['over_limit']['input'], 2_000_000)
            self.assertEqual(window['per_1_percent']['input'], 50_000)

    def test_sparse_window_is_listed_with_partial_reason(self):
        with tempfile.TemporaryDirectory() as temp:
            result = self.report(Path(temp), sparse=True)
            latest = result['weekly_windows'][1]
            self.assertTrue(latest['partial'])
            self.assertEqual(latest['partial_reasons'],
                             ['below min_samples', 'fewer than 5 segment samples'])
            self.assertEqual(latest['quota_funded']['input'], 1_000_000)
            self.assertEqual(latest['over_limit']['input'], 0)
            self.assertEqual(len(result['weekly_windows']), 4)


    def test_latest_five_resets_ignore_cycle_date_filters(self):
        dates = ('2026-05-01', '2026-05-08', '2026-05-15', '2026-05-22', '2026-05-29', '2026-06-05')
        with tempfile.TemporaryDirectory() as temp:
            for label, options in (
                ('since', {'since': '2026-06-01', 'until': '2026-06-30'}),
                ('lookback', {'since': None, 'until': None, 'cycle_days': 1}),
                ('until', {'since': '2026-05-01', 'until': '2026-05-02'}),
            ):
                with self.subTest(label=label):
                    result = self.report(Path(temp) / label, windows=None, dates=dates, **options)
                    selected = [w for w in result['weekly_windows'] if w['account'] == 'a']
                    self.assertEqual([w['first_sample_time'][:10] for w in selected], list(dates[1:]))
                    self.assertEqual(result['meta']['windows'], 5)
                    self.assertEqual([c['recency_rank'] for c in result['account_comparison'] if c['account'] == 'a'],
                                     [1, 2, 3, 4, 5])
            cli = subprocess.run(['python3', str(ROOT / 'scripts/collect.py'), '--home',
                                  f'a={Path(temp) / "since" / "a"}', '--out', str(Path(temp) / 'cli'),
                                  '--since', '2026-06-01', '--until', '2026-06-30'],
                                 capture_output=True, text=True, timeout=15)
            self.assertEqual(cli.returncode, 0, cli.stderr)
            self.assertEqual(json.loads((Path(temp) / 'cli' / 'usage.json').read_text())['meta']['windows'], 5)
            excluded = self.report(Path(temp) / 'excluded', windows=None, dates=dates,
                                   account_from=['a=2026-06-01'])
            self.assertEqual([w['first_sample_time'][:10] for w in excluded['weekly_windows'] if w['account'] == 'a'],
                             ['2026-06-05'])

    def test_default_cycle_range_includes_old_data_and_capacity(self):
        with tempfile.TemporaryDirectory() as temp:
            result = self.report(Path(temp), since=None, until=None, cycle_days=None)
            self.assertIsNone(result['meta']['cycle_since'])
            self.assertEqual(len(result['cycles']), 6)
            self.assertEqual(result['cycles'][0]['start'][:10], '2026-07-01')
            self.assertEqual(len(result['capacity']['a']), 3)
            self.assertEqual(result['summary']['per_model_full_window']['gpt-5.6-sol']['windows'], 6)

    def test_capacity_cutoff_and_unchanged_windows(self):
        with tempfile.TemporaryDirectory() as temp:
            for label, values, flag, expected, cutoff in (
                ('percent', (0, 50, 100, 100), False, 200, '2026-07-01T00:02:00Z'),
                ('flag', (0, 50, 80, 80), True, 200, '2026-07-01T00:02:00Z'),
                ('absent', (0, 20, 40, 60), False, 300, None),
            ):
                with self.subTest(label=label):
                    home = Path(temp) / label
                    rows = [turn('2026-07-01T00:00:00Z', 'gpt-5.6-sol')]
                    for index, used in enumerate(values):
                        stamp = f'2026-07-01T00:0{index}:00Z'
                        limits = {slot: {'window_minutes': minutes, 'used_percent': used, 'resets_at': 1783382400}
                                  for slot, minutes in (('primary', 300), ('secondary', 10080))}
                        if flag and index >= 2: limits['rateLimitReachedType'] = 'rate_limit_reached'
                        rows.append(count(stamp, {}, {}, rate_limits=limits))
                        if index: rows.append(record(stamp, 100, 0, 10, response_id=f'{label}-{index}'))
                    write_rollout(home, 'rollout-capacity.jsonl', rows)
                    windows = runs.capacity({'a': str(home)}, load_prices(str(ROOT / 'prices.json')))['a']
                    weekly = next(w for w in windows if w['kind'] == 'weekly')
                    hourly = next(w for w in windows if w['kind'] == 'five_hour')
                    self.assertEqual(weekly['by_model_effort'][0]['input'], expected)
                    self.assertEqual(weekly['exhaustion_at_utc'], cutoff)
                    self.assertEqual(weekly['over_limit_records'], 0 if cutoff is None else 1)
                    self.assertEqual(hourly['by_model_effort'][0]['input'], 300)
                    self.assertNotIn('exhaustion_at_utc', hourly)

    def test_weekly_table_values_and_legacy_visibility(self):
        with tempfile.TemporaryDirectory() as temp:
            result = self.report(Path(temp), balances=True)
            page = render.render(result)
            self.assertIn('class="panel" id="weekly-windows" hidden', page)
            # Execute the generated page's definitions with a minimal DOM; no browser or provider network.
            javascript = page.split('<script>')[1].split('</script>')[0]
            definitions = javascript.split('  let embedded;')[0]
            driver = r"""
const fs = require('fs');
const fixture = JSON.parse(fs.readFileSync(0, 'utf8'));
class Node {
  constructor(tag='div') { this.tag = tag; this.attrs = {}; this.children = []; this.textContent = ''; }
  setAttribute(k,v) { this.attrs[k] = v; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children = nodes; }
  addEventListener() {}
}
const nodes = new Map();
global.document = {getElementById: id => {
  if (!nodes.has(id)) nodes.set(id, new Node());
  return nodes.get(id);
}, createElement: tag => new Node(tag), addEventListener() {}};
nodes.set('report-config', {textContent:'{}'});
global.matchMedia = () => ({addEventListener() {}});
"""
            probe = r"""
    data = validate(fixture); renderWeeklyWindows();
    const flatten = n => [n.textContent, ...n.children.flatMap(flatten)];
    console.log(JSON.stringify({heading:$('weekly-windows-heading').textContent,
      hidden:$('weekly-windows').hidden, values:flatten($('weekly-windows-table')),
      note:$('weekly-windows-note').textContent,
      titles:JSON.stringify($('weekly-windows-table')),
      rows:$('weekly-windows-table').children[0].children[0].children[2].children.map(row => row.children.map(cell => cell.textContent))}));
    const original = fixture.account_comparison; fixture.account_comparison = {};
    let refused = false; try { validate(fixture); } catch (error) { refused = true; }
    console.log(JSON.stringify({refused})); fixture.account_comparison = original;
    fixture.weekly_windows[0].purchased_credits_used = null;
    fixture.weekly_windows[0].purchased_credits_reason = 'fewer than two over-limit balance observations';
    renderWeeklyWindows();
    console.log(JSON.stringify({titles:JSON.stringify($('weekly-windows-table'))}));
    fixture.weekly_windows = []; renderWeeklyWindows();
    console.log(JSON.stringify({values:flatten($('weekly-windows-table'))}));
    delete fixture.weekly_windows; data = validate(fixture); renderWeeklyWindows();
    console.log(JSON.stringify({hidden:$('weekly-windows').hidden}));
})();
"""
            script = Path(temp) / 'table-check.js'
            script.write_text(driver + definitions + probe)
            output = subprocess.run(['node', str(script)], input=json.dumps(result), text=True,
                                    capture_output=True, timeout=15,
                                    env={**os.environ, 'TZ': 'UTC'})
            self.assertEqual(output.returncode, 0, output.stderr)
            table, invalid, missing, empty, legacy = [json.loads(line) for line in output.stdout.splitlines()]
            self.assertEqual(table['heading'], 'Weekly windows (last 2)')
            self.assertFalse(table['hidden'])
            for header in ('Account', 'Plan', 'Reset (local)', 'Used % (start→peak)',
                           'Quota-funded input tokens', 'Quota-funded USD', 'USD per 1 %',
                           'Ratio to baseline (per 1 %)', 'Over-limit input tokens',
                           'Over-limit USD', 'Purchased credits used', 'Partial'):
                self.assertIn(header, table['values'])
            for value in ('a', 'pro', '21 Jul 2026, 00:00', '0% → 100%', '4 M', '$32.12', '$0.32', '1', '2 M', '$16.06', '20'):
                self.assertIn(value, table['values'])
            self.assertEqual(table['rows'][0], ['a', 'pro', '21 Jul 2026, 00:00', '0% → 100%',
                                                '4 M', '$32.12', '$0.32', '1', '2 M', '$16.06', '20', ''])
            self.assertEqual([row[0] for row in table['rows']], ['a', 'a', 'b', 'b'])
            self.assertEqual(table['rows'][1][2], '14 Jul 2026, 00:00')
            self.assertIn('fewer than two over-limit balance observations', missing['titles'])
            self.assertIn('No weekly windows to display.', empty['values'])
            self.assertEqual(table['note'], 'Baseline account: a. Per-1 % values use quota-funded usage only.')
            self.assertEqual(invalid, {'refused': True})
            self.assertEqual(legacy, {'hidden': True})
