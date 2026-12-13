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
            self.assertIn('id="weekly-windows" hidden', page)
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
            self.assertEqual(table['heading'], '每週額度窗口 · 最近 2 個')
            self.assertFalse(table['hidden'])
            # Headers are zh-TW labels with the English technical key underneath.
            for header in ('帳號', '額度加權', 'Account', 'Plan', 'Reset (local)', 'Used % (start→peak)',
                           'Quota-funded input tokens', 'Quota-funded USD', 'Quota-weighted USD', 'USD per 1 %',
                           'Ratio to baseline (per 1 %)', 'Over-limit input tokens',
                           'Over-limit USD', 'Purchased credits used', 'Partial'):
                self.assertIn(header, table['values'])
            for value in ('a', 'pro', '2026-07-21 00:00', '0% → 100%', '4M', '$32.12', '$0.32', '1', '2M', '$16.06', '20'):
                self.assertIn(value, table['values'])
            # gpt-5.6-sol is a 1x model, so the quota-weighted column equals the raw quota-funded USD.
            self.assertEqual(table['rows'][0], ['a', 'pro', '2026-07-21 00:00', '0% → 100%',
                                                '4M', '$32.12', '$32.12', '$0.32', '1', '2M', '$16.06', '20', ''])
            self.assertEqual([row[0] for row in table['rows']], ['a', 'a', 'b', 'b'])
            self.assertEqual(table['rows'][1][2], '2026-07-14 00:00')
            self.assertIn('fewer than two over-limit balance observations', missing['titles'])
            self.assertIn('沒有可顯示的每週窗口。', empty['values'])
            self.assertEqual(table['note'], '基準帳號：a。每 1% 數值只計入額度內（quota-funded）用量；加權欄 = 原始 ÷ 額度倍率。')
            self.assertEqual(invalid, {'refused': True})
            self.assertEqual(legacy, {'hidden': True})


    def observed_report(self, root, observations, token_times=(), windows=5):
        home = root / 'synthetic'
        rows = [turn('2026-07-01T00:00:00Z', 'gpt-5.6-sol')]
        for observation in observations:
            minute, reset, used, reached = observation[:4]
            value = {'window_minutes': 10080, 'resets_at': reset}
            if used is not None: value['used_percent'] = used
            if reached: value['rate_limit_reached_type'] = 'rate_limit_reached'
            if len(observation) > 4: value['credits'] = {'balance': observation[4]}
            rows.append(count(f'2026-07-01T00:{minute:02}:00Z', {}, {},
                              rate_limits={'secondary': value, 'plan_type': 'pro'}))
        for minute in token_times:
            rows.append(record(f'2026-07-01T00:{minute:02}:00Z', 100, 0, 10,
                               response_id=f'token-{minute}'))
        rows.sort(key=lambda row: row['timestamp'])
        write_rollout(home, 'rollout-observed.jsonl', rows)
        args = argparse.Namespace(provider='codex', prices=str(ROOT / 'prices.json'),
                                  subscription_prices=str(ROOT / 'prices.subscription.json'),
                                  tz=0, since='2026-07-01', until='2026-07-31', last_days=14,
                                  cycle_days=None, home=[f'a={home}'], accounts_root=None, accounts=None,
                                  account_from=None, min_samples=5, min_tokens=0,
                                  complete_pct=95, era_split=None, redact_homes=True,
                                  out=str(root / 'out'), windows=windows, baseline_account='a')
        return collect(args)

    # REGRESSION (v2): the CLI reports one weekly reset with seconds-to-minutes of jitter across
    # concurrent sessions (measured spread up to 54 s; distinct windows were >= 4 h apart).
    # resets_at values within 900 s are one window; v1 split them into separate windows.
    def test_jittered_resets_sixty_seconds_apart_are_one_window(self):
        with tempfile.TemporaryDirectory() as temp:
            result = self.observed_report(Path(temp), [(0, 1783382400, 0, False),
                (1, 1783382400, 10, False), (2, 1783382460, 5, False),
                (3, 1783382460, 10, False)], (1, 3))
            self.assertEqual([w['resets_at'] for w in result['weekly_windows']], [1783382400])
            self.assertEqual([w['resets_at'] for w in result['capacity']['a']], [1783382400])
            self.assertEqual([w['quota_funded']['input'] for w in result['weekly_windows']], [200])

    # An early reset moves resets_at by hours or days and starts its own window.
    def test_early_reset_hours_apart_stays_distinct(self):
        with tempfile.TemporaryDirectory() as temp:
            result = self.observed_report(Path(temp), [(0, 1783382400, 0, False),
                (1, 1783382400, 90, False), (2, 1783382400 + 4 * 3600, 0, False),
                (3, 1783382400 + 4 * 3600, 10, False)], (1, 3))
            self.assertEqual([w['resets_at'] for w in result['weekly_windows']], [1783382400, 1783382400 + 4 * 3600])
            self.assertEqual([w['quota_funded']['input'] for w in result['weekly_windows']], [100, 100])

    # REGRESSION: attribution order and last-N reset order are independent.
    def test_reverse_reset_order_preserves_windows_and_last_n(self):
        observations = [(0, 1783468800, 0, False), (1, 1783468800, 10, False),
                        (2, 1783382400, 0, False), (3, 1783382400, 10, False)]
        with tempfile.TemporaryDirectory() as temp:
            result = self.observed_report(Path(temp) / 'all', observations, (1, 3, 4))
            self.assertEqual([w['resets_at'] for w in result['weekly_windows']], [1783382400, 1783468800])
            self.assertEqual([w['quota_funded']['input'] for w in result['weekly_windows']], [200, 100])
            self.assertEqual([w['by_model_effort'][0]['input'] for w in result['capacity']['a']], [200, 100])
            latest = self.observed_report(Path(temp) / 'latest', observations, (1, 3), windows=1)
            self.assertEqual([w['resets_at'] for w in latest['weekly_windows']], [1783468800])

    # REGRESSION: a reached flag before percentage samples is cutoff evidence.
    def test_flag_before_percentages_excludes_later_quota_tokens(self):
        with tempfile.TemporaryDirectory() as temp:
            result = self.observed_report(Path(temp), [(0, 1783382400, None, True),
                (1, 1783382400, 80, False), (2, 1783382400, 90, False)], (2,))
            window = result['weekly_windows'][0]
            self.assertEqual(window['exhaustion_at_utc'], '2026-07-01T00:00:00Z')
            self.assertEqual(window['quota_funded']['input'], 0)
            self.assertEqual(window['over_limit']['input'], 100)
            capacity = result['capacity']['a'][0]
            self.assertEqual(capacity['exhaustion_at_utc'], '2026-07-01T00:00:00Z')
            self.assertEqual(capacity['by_model_effort'], [])
            self.assertEqual(capacity['over_limit_records'], 1)

    # REGRESSION: flag-only windows are listed and the null cell has a reason.
    def test_flag_only_window_lists_null_percentages_and_renders_reason(self):
        with tempfile.TemporaryDirectory() as temp:
            result = self.observed_report(Path(temp), [(0, 1783382400, None, True)])
            self.assertEqual(len(result['weekly_windows']), 1)
            window = result['weekly_windows'][0]
            self.assertEqual([window[k] for k in ('start_pct', 'peak_pct', 'end_pct', 'consumed_pct')],
                             [None, None, None, None])
            self.assertEqual((window['partial'], window['complete']), (True, False))
            self.assertIn('no percentage samples', window['partial_reasons'])
            self.assertEqual(result['capacity']['a'], [])
            definitions = render.render(result).split('<script>')[1].split('  let embedded;')[0]
            driver = r"""
const fixture = JSON.parse(require('fs').readFileSync(0, 'utf8'));
class Node {
  constructor() { this.children=[]; this.textContent=''; this.attrs={}; }
  setAttribute(k,v) { this.attrs[k]=v; }
  append(...nodes) { this.children.push(...nodes); }
  replaceChildren(...nodes) { this.children=nodes; }
  addEventListener() {}
}
const nodes=new Map();
global.document={getElementById:id=>{if(!nodes.has(id))nodes.set(id,new Node());return nodes.get(id);},
  createElement:()=>new Node(),addEventListener(){}};
nodes.set('report-config',{textContent:'{}'});
global.matchMedia=()=>({addEventListener(){}});
"""
            probe = r"""
 data=validate(fixture); renderWeeklyWindows();
 const row=$('weekly-windows-table').children[0].children[0].children[2].children[0];
 console.log(JSON.stringify({text:row.children[3].textContent,title:row.children[3].attrs.title}));
 for(const change of [w=>w.partial=false,w=>w.complete=true,w=>w.partial_reasons=[],w=>w.end_pct=0]) {
   const invalid=JSON.parse(JSON.stringify(fixture)); change(invalid.weekly_windows[0]);
   let refused=false;try{validate(invalid);}catch(error){refused=true;}
   console.log(JSON.stringify(refused));
 }
})();
"""
            script = Path(temp) / 'null-cell.js'
            script.write_text(driver + definitions + probe)
            output = subprocess.run(['node', str(script)], input=json.dumps(result), text=True,
                                    capture_output=True, timeout=15)
            self.assertEqual(output.returncode, 0, output.stderr)
            self.assertEqual([json.loads(line) for line in output.stdout.splitlines()],
                             [{'text': '—', 'title': 'no percentage samples'}, True, True, True, True])
            balance_only = self.observed_report(Path(temp) / 'balance',
                [(0, 1783382400, None, False, 100)])
            self.assertEqual(len(balance_only['weekly_windows']), 1)
            self.assertEqual(balance_only['weekly_windows'][0]['start_pct'], None)
            self.assertEqual(balance_only['weekly_windows'][0]['partial'], True)
            self.assertEqual(balance_only['capacity']['a'], [])
            delimiter = self.observed_report(Path(temp) / 'delimiter',
                [(0, 1783382400, 0, False), (1, 1783389600, None, True),
                 (3, 1783382400, 10, False)], (2,))
            self.assertEqual([w['resets_at'] for w in delimiter['weekly_windows']], [1783382400, 1783389600])
            self.assertEqual([w['quota_funded']['input'] for w in delimiter['weekly_windows']], [0, 0])
            self.assertEqual([w['over_limit']['input'] for w in delimiter['weekly_windows']], [0, 100])
            self.assertEqual([w['resets_at'] for w in delimiter['capacity']['a']], [1783382400])
            self.assertEqual(delimiter['capacity']['a'][0]['by_model_effort'], [])

    # REGRESSION: both equal-start rows survive, with one deterministic owner.
    def test_equal_start_boundary_belongs_to_greater_reset_once(self):
        with tempfile.TemporaryDirectory() as temp:
            observations = [(minute, reset, used, False)
                            for reset in (1783382400, 1783389600)
                            for minute, used in enumerate((0, 25, 50, 75, 100))]
            result = self.observed_report(Path(temp), observations, (1,))
            self.assertEqual([w['resets_at'] for w in result['weekly_windows']], [1783382400, 1783389600])
            self.assertEqual([w['quota_funded']['input'] for w in result['weekly_windows']], [0, 100])
            self.assertEqual(sum(w['quota_funded']['input'] + w['over_limit']['input']
                                 for w in result['weekly_windows']), 100)
            self.assertEqual(result['capacity']['a'][0]['by_model_effort'], [])
            self.assertEqual(result['capacity']['a'][1]['by_model_effort'][0]['input'], 100)

    # PRESERVATION: ordinary two-hour-separated reset identities already survive.
    def test_resets_two_hours_apart_remain_distinct(self):
        with tempfile.TemporaryDirectory() as temp:
            result = self.observed_report(Path(temp), [(0, 1783382400, 0, False),
                (1, 1783382400, 10, False), (2, 1783389600, 0, False),
                (3, 1783389600, 10, False)], (1, 3))
            self.assertEqual([w['resets_at'] for w in result['weekly_windows']], [1783382400, 1783389600])
            self.assertEqual([w['resets_at'] for w in result['capacity']['a']], [1783382400, 1783389600])
            self.assertEqual([w['quota_funded']['input'] for w in result['weekly_windows']], [100, 100])
