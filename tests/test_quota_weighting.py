"""gpt-6.3-astra 3x quota weighting, model pricing, archive auto-detection and the redesigned renderer.

Synthetic rollouts only; no host homes are read.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from scripts import render
from scripts.collect import (collect, load_prices, load_quota_weights, parse_extra_sessions,
                             quota_entry, quota_multiplier)
from scripts.providers import codex
from tests.test_codex_provider import count, record, session_meta, turn, write_rollout

ROOT = Path(__file__).resolve().parents[1]
SOL = {'input': 2.0, 'cached': 0.1, 'output': 10.0}      # gpt-6.2-sol, published 2026-12-13
ASTRA = {'input': 8.0, 'cached': 0.4, 'output': 40.0}    # gpt-6.3-astra, published 2026-12-13


def priced(i, c, o, rates):
    return ((i - c) * rates['input'] + c * rates['cached'] + o * rates['output']) / 1e6


def collect_args(root, homes, **extra):
    values = dict(provider='codex', prices=str(ROOT / 'prices.json'),
                  subscription_prices=str(ROOT / 'prices.subscription.json'), tz=0,
                  since='2026-07-01', until='2026-07-31', last_days=14, cycle_days=None,
                  home=homes, accounts_root=None, accounts=None, account_from=None,
                  min_samples=1, min_tokens=0, complete_pct=95, era_split=None, redact_homes=True,
                  out=str(Path(root) / 'out'), windows=5, baseline_account=None, extra_sessions=None)
    values.update(extra)
    return argparse.Namespace(**values)


def weekly(stamp, used, reset=1783382400):
    return count(stamp, {}, {}, rate_limits={'secondary': {'window_minutes': 10080, 'used_percent': used,
                                                            'resets_at': reset}, 'plan_type': 'pro'})


class QuotaTableTests(unittest.TestCase):
    def test_bundled_table_gives_gpt_6_3_astra_three_times_the_quota(self):
        table = load_quota_weights(str(ROOT / 'prices.quota.json'))
        self.assertEqual(quota_multiplier(table, 'gpt-6.3-astra'), 3.0)
        for model in ('gpt-6.2-astra', 'gpt-6.2-sol', 'gpt-6.1-terra', 'codex-auto-review', 'claude-opus-5-5'):
            self.assertEqual(quota_multiplier(table, model), 1.0, model)

    def test_exact_entry_beats_longest_prefix_and_dates_limit_entries(self):
        table = {'default_multiplier': 1, 'models': {'gpt-7-astra': {'quota_multiplier': 3, 'effective_from': '2026-12-01',
                                                                     'effective_until': '2027-01-01'}},
                 'prefix_rules': [{'prefix': 'gpt-7', 'quota_multiplier': 2}, {'prefix': 'gpt-7-astra', 'quota_multiplier': 4}]}
        self.assertEqual(quota_multiplier(table, 'gpt-7-astra', '2026-12-13T00:00:00Z'), 3.0)
        # Outside the entry's period the longest matching prefix applies.
        self.assertEqual(quota_multiplier(table, 'gpt-7-astra', '2027-01-02T00:00:00Z'), 4.0)
        self.assertEqual(quota_multiplier(table, 'gpt-7-astra-mini', '2026-12-13T00:00:00Z'), 4.0)
        self.assertEqual(quota_multiplier(table, 'gpt-7-sol'), 2.0)
        self.assertEqual(quota_entry(table, 'gpt-5.6-sol'), (1.0, None))

    def test_missing_table_is_all_one_and_invalid_multiplier_is_refused(self):
        self.assertEqual(quota_multiplier(load_quota_weights(None), 'gpt-6.3-astra'), 1.0)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'quota.json'
            path.write_text(json.dumps({'models': {'gpt-6.3-astra': {'quota_multiplier': 0}}}))
            with self.assertRaises(ValueError):
                load_quota_weights(str(path))


class ModelPricingTests(unittest.TestCase):
    def test_current_models_are_priced_without_fallback(self):
        prices = load_prices(str(ROOT / 'prices.json'))
        for model in ('gpt-6.3-astra', 'gpt-6.2-astra', 'gpt-6.2-sol', 'gpt-6.1-sol', 'gpt-6.1-terra',
                      'gpt-6-astra', 'codex-auto-review', 'claude-opus-5-5', 'sol', 'terra', 'astra',
                      'gpt-6-terra', 'gpt-6.1-astra'):
            self.assertIn(model, prices['models'], model)
            self.assertIsNotNone(prices['models'][model]['short']['input'], model)
        self.assertEqual({k: prices['models']['gpt-6.3-astra']['short'][k] for k in ASTRA}, ASTRA)
        # The documented >272K rule fills the long column for gpt-6* models.
        self.assertEqual(prices['models']['gpt-6.3-astra']['long']['input'], 16.0)
        self.assertEqual(prices['models']['sol'], prices['models']['gpt-6.2-sol'])
        self.assertIn('sol = gpt-6.2-sol (alias)', prices['_overrides_used'])
        # Published rates stay authoritative (the merge only added models).
        self.assertEqual(prices['models']['gpt-5.6-sol']['short']['input'], 4.0)


class WeightedCollectTests(unittest.TestCase):
    def build(self, root, **extra):
        home = Path(root) / 'home'
        write_rollout(home, 'rollout-2026-07-01T00-00-00-mixed.jsonl', [
            session_meta('2026-07-01T00:00:00Z', session_id='s-mixed'),
            turn('2026-07-01T00:00:00Z', 'gpt-6.3-astra'),
            weekly('2026-07-01T00:00:00Z', 0),
            record('2026-07-01T00:00:01Z', 200_000, 40_000, 10_000, 'astra-1'),
            weekly('2026-07-01T00:00:02Z', 10),
            weekly('2026-07-01T00:00:10Z', 10),   # a cycle needs at least five samples in its segment
            weekly('2026-07-01T00:00:20Z', 10),
            turn('2026-07-01T00:01:00Z', 'gpt-6.2-sol'),
            record('2026-07-01T00:01:01Z', 250_000, 100_000, 20_000, 'sol-1'),
            weekly('2026-07-01T00:01:02Z', 20),
        ])
        return collect(collect_args(root, [f'acc={home}'], **extra))

    def test_daily_cycles_windows_and_sessions_carry_raw_and_weighted_usd(self):
        with tempfile.TemporaryDirectory() as temp:
            report = self.build(temp)
            astra_raw = priced(200_000, 40_000, 10_000, ASTRA)
            sol_raw = priced(250_000, 100_000, 20_000, SOL)
            day = report['daily']['2026-07-01']['acc']
            self.assertAlmostEqual(day['gpt-6.3-astra']['usd'], astra_raw)
            self.assertAlmostEqual(day['gpt-6.3-astra']['usd_quota_weighted'], astra_raw / 3)
            self.assertEqual(day['gpt-6.3-astra']['quota_boosted_requests'], 1)
            self.assertAlmostEqual(day['gpt-6.2-sol']['usd_quota_weighted'], sol_raw)
            self.assertEqual(day['gpt-6.2-sol']['quota_boosted_requests'], 0)
            self.assertAlmostEqual(day['gpt-6.3-astra']['credits_quota_weighted'], day['gpt-6.3-astra']['credits'] / 3)
            self.assertEqual(report['meta']['unpriced_models'], {})
            hourly = report['hourly']['2026-07-01T00:00Z']['acc']
            self.assertAlmostEqual(hourly['gpt-6.3-astra']['usd_quota_weighted'], astra_raw / 3)

            window = report['weekly_windows'][0]
            self.assertAlmostEqual(window['quota_funded']['usd'], astra_raw + sol_raw)
            self.assertAlmostEqual(window['quota_funded']['usd_quota_weighted'], astra_raw / 3 + sol_raw)
            self.assertAlmostEqual(window['per_1_percent']['usd_quota_weighted'], (astra_raw / 3 + sol_raw) / 20)
            cycle = report['cycles'][0]
            self.assertEqual(cycle['usd_quota_weighted'], round(astra_raw / 3 + sol_raw, 2))
            self.assertEqual(cycle['usd_quota_weighted_per_pct'], round((astra_raw / 3 + sol_raw) / 20, 2))

            session, = report['sessions']
            self.assertEqual((session['account'], session['session_id'], session['archived']), ('acc', 's-mixed', False))
            self.assertAlmostEqual(session['usd'], round(astra_raw + sol_raw, 4))
            self.assertAlmostEqual(session['usd_quota_weighted'], round(astra_raw / 3 + sol_raw, 4))
            self.assertEqual(set(session['models']), {'gpt-6.3-astra', 'gpt-6.2-sol'})
            self.assertEqual(report['meta']['sessions_total'], 1)

            weights = report['meta']['quota_weights']
            self.assertEqual(weights['models']['gpt-6.3-astra']['quota_multiplier'], 3)
            self.assertEqual(weights['observed'], {'gpt-6.2-sol': 1.0, 'gpt-6.3-astra': 3.0})

    def test_alternative_table_changes_only_the_weighted_view(self):
        with tempfile.TemporaryDirectory() as temp:
            table = Path(temp) / 'quota.json'
            table.write_text(json.dumps({'default_multiplier': 1, 'models': {'gpt-6.2-sol': {'quota_multiplier': 2}}}))
            report = self.build(temp, quota_weights=str(table))
            day = report['daily']['2026-07-01']['acc']
            self.assertAlmostEqual(day['gpt-6.3-astra']['usd_quota_weighted'], day['gpt-6.3-astra']['usd'])
            self.assertAlmostEqual(day['gpt-6.2-sol']['usd_quota_weighted'], day['gpt-6.2-sol']['usd'] / 2)


class ArchiveTests(unittest.TestCase):
    def rollout(self, home, name, rid, stamp='2026-07-01T00:00:01Z', tokens=1000):
        write_rollout(home, name, [turn('2026-07-01T00:00:00Z', 'gpt-6.3-astra'), record(stamp, tokens, 0, 10, rid)])

    def test_auto_archive_detects_root_and_never_double_counts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            home = root / 'accounts' / 'acc'
            archive = root / 'archive'
            self.rollout(home, 'rollout-live-and-archived.jsonl', 'r-both')
            self.rollout(archive / 'acc', 'rollout-live-and-archived.jsonl', 'r-both')   # same rollout, archived copy
            self.rollout(archive / 'acc', 'rollout-archived-only.jsonl', 'r-old', tokens=3000)
            with mock.patch.dict(os.environ, {'USAGE_REPORT_ARCHIVE_ROOT': str(archive)}):
                extra = parse_extra_sessions(None, {'acc': str(home)}, auto_archive=True)
                # Explicit and auto-detected entries naming the same directory are scanned once.
                both = parse_extra_sessions([f'*={archive}'], {'acc': str(home)}, auto_archive=True)
                report = collect(collect_args(root, [f'acc={home}'], auto_archive=True))
            self.assertEqual(extra, {'acc': [str(archive / 'acc' / 'sessions')]})
            self.assertEqual(both, extra)
            day = report['daily']['2026-07-01']['acc']['gpt-6.3-astra']
            self.assertEqual((day['input'], day['requests']), (4000, 2))
            self.assertEqual(report['meta']['extra_session_roots'], {'acc': 1})
            self.assertTrue(report['meta']['auto_archive'])
            flags = {s['rollout']: s['archived'] for s in report['sessions']}
            self.assertEqual(flags, {'rollout-live-and-archived.jsonl': False, 'rollout-archived-only.jsonl': True})

    def test_without_flag_or_root_nothing_is_added(self):
        with tempfile.TemporaryDirectory() as temp:
            with mock.patch.dict(os.environ, {'USAGE_REPORT_ARCHIVE_ROOT': str(Path(temp) / 'missing')}):
                self.assertEqual(parse_extra_sessions(None, {'acc': temp}, auto_archive=True), {})
                self.assertEqual(parse_extra_sessions(None, {'acc': temp}), {})

    @unittest.skipUnless(shutil.which('zstd'), 'zstd binary not installed')
    def test_zstd_archive_copy_of_live_rollout_is_read_once(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp); home = root / 'home'; archive = root / 'archive' / 'home'
            self.rollout(home, 'rollout-dup.jsonl', 'r-dup')
            self.rollout(archive, 'rollout-dup.jsonl', 'r-dup')
            src = archive / 'sessions' / '2026' / '07' / '01' / 'rollout-dup.jsonl'
            subprocess.run(['zstd', '-q', '--long=27', '--rm', str(src)], check=True)
            recs, _ = codex.scan({'home': str(home)}, extra_sessions={'home': [str(archive / 'sessions')]})
            self.assertEqual(len(recs), 1)


class ParallelScanTests(unittest.TestCase):
    def test_parallel_scan_matches_sequential_scan(self):
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp) / 'home'
            for index in range(24):
                rows = [session_meta('2026-07-01T00:00:00Z', session_id=f's{index}'),
                        turn('2026-07-01T00:00:00Z', 'gpt-6.3-astra' if index % 2 else 'gpt-6.2-sol'),
                        weekly(f'2026-07-01T00:{index:02}:00Z', index)]
                rows += [record(f'2026-07-01T00:{index:02}:{k:02}Z', 100 + k, k, 5, f'r{index}-{k}') for k in range(1, 4)]
                rows.append(record('2026-07-01T00:59:00Z', 9, 0, 1, 'shared-response'))   # replayed in every file: kept once
                write_rollout(home, f'rollout-{index:03}.jsonl', rows)
            results = []
            for workers in ('1', '4'):
                quota = []
                with mock.patch.dict(os.environ, {'USAGE_REPORT_WORKERS': workers}):
                    stats = []
                    recs, series = codex.scan({'h': str(home)}, quota_callback=lambda *a: quota.append(a), session_stats=stats)
                results.append((recs, series, quota, [(s['rollout'], len(s['records'])) for s in stats]))
            self.assertEqual(results[0], results[1])
            self.assertEqual(sum(1 for r in results[0][0] if r[3] == 9), 1)


class RendererTests(unittest.TestCase):
    def fixture(self, temp):
        home = Path(temp) / 'home'
        write_rollout(home, 'rollout-2026-07-01T00-00-00-a.jsonl', [
            session_meta('2026-07-01T00:00:00Z', session_id='s-a'),
            turn('2026-07-01T00:00:00Z', 'gpt-6.3-astra'),
            weekly('2026-07-01T00:00:00Z', 0),
            record('2026-07-01T00:00:01Z', 240_000, 0, 0, 'a-1'),  # below the 272K long-context threshold
            weekly('2026-07-01T00:00:02Z', 30),
        ])
        return collect(collect_args(temp, [f'acc={home}']))

    def test_page_is_self_contained_with_one_bare_script_that_parses(self):
        with tempfile.TemporaryDirectory() as temp:
            page = render.render(self.fixture(temp))
            self.assertEqual(page.count('<script>'), 1)
            self.assertIn('<html lang="zh-Hant-TW"', page)
            for label in ('原始 API 價值', '額度加權', '模型與 3× 額度加權', 'data-range="7"', 'data-range="all"', 'data-mode="weighted"', 'id="theme-toggle"'):
                self.assertIn(label, page)
            self.assertIsNone(re.search(r'''(?:src|href)=["']https?://''', page), 'external resource reference')
            self.assertNotIn('@import', page)
            script = Path(temp) / 'page.js'
            script.write_text(page.split('<script>')[1].split('</script>')[0])
            if shutil.which('node'):
                check = subprocess.run(['node', '--check', str(script)], capture_output=True, text=True, timeout=30)
                self.assertEqual(check.returncode, 0, check.stderr)
            embedded = json.loads(re.search(r'<script type="application/json" id="usage-data">(.*?)</script>', page, re.S).group(1))
            bucket = embedded['hourly']['2026-07-01T00:00Z']['acc']
            self.assertNotIn('_service_tiers', bucket)
            self.assertAlmostEqual(bucket['gpt-6.3-astra']['usd_quota_weighted'], 0.64)
            with self.assertRaises(ValueError):
                render.render(self.fixture(temp), theme='sepia')

    @unittest.skipUnless(shutil.which('node'), 'node not installed')
    def test_javascript_weighting_matches_collector_and_falls_back_for_old_json(self):
        with tempfile.TemporaryDirectory() as temp:
            report = self.fixture(temp)
            definitions = render.render(report).split('<script>')[1].split('  let embedded;')[0]
            driver = r"""
const fixture = JSON.parse(require('fs').readFileSync(0, 'utf8'));
class Node { constructor() { this.children = []; this.attrs = {}; this.textContent = ''; } setAttribute(k, v) { this.attrs[k] = v; }
  append(...n) { this.children.push(...n); } replaceChildren(...n) { this.children = n; } addEventListener() {} }
const nodes = new Map();
global.document = {getElementById: id => { if (!nodes.has(id)) nodes.set(id, new Node()); return nodes.get(id); }, createElement: () => new Node(), addEventListener() {}};
nodes.set('report-config', {textContent: JSON.stringify({quotaWeights: {default_multiplier: 1, models: {'gpt-6.3-astra': {quota_multiplier: 3}}, prefix_rules: []}})});
global.matchMedia = () => ({matches: false, addEventListener() {}});
"""
            probe = r"""
  const out = {};
  data = validate(fixture); rebucketHourly(); days = calendarDays(); state.range = 'all';
  const total = rows => rows.reduce((t, r) => ({usd: t.usd + r.total.usd, wusd: t.wusd + r.total.wusd}), {usd: 0, wusd: 0});
  out.collector = total(dayRows());
  out.multiplier = multiplierOf('gpt-6.3-astra'); out.sol = multiplierOf('gpt-6.2-sol');
  state.mode = 'weighted'; out.value = valueOf(dayRows().find(r => r.observed).total);
  // Older usage JSON: no usd_quota_weighted and no meta.quota_weights -> config table fallback.
  const old = JSON.parse(JSON.stringify(fixture)); delete old.meta.quota_weights;
  for (const accounts of Object.values(old.hourly)) for (const b of Object.values(accounts)) for (const [k, v] of Object.entries(b)) if (!k.startsWith('_')) delete v.usd_quota_weighted;
  data = validate(old); rebucketHourly(); days = calendarDays();
  out.fallback = total(dayRows());
  console.log(JSON.stringify(out));
})();
"""
            script = Path(temp) / 'weights.js'
            script.write_text(driver + definitions + probe)
            run = subprocess.run(['node', str(script)], input=json.dumps(report), text=True, capture_output=True, timeout=30,
                                 env={**os.environ, 'TZ': 'UTC'})
            self.assertEqual(run.returncode, 0, run.stderr)
            out = json.loads(run.stdout)
            self.assertAlmostEqual(out['collector']['usd'], 1.92)
            self.assertAlmostEqual(out['collector']['wusd'], 0.64)
            self.assertEqual((out['multiplier'], out['sol']), (3, 1))
            self.assertAlmostEqual(out['value'], 0.64)
            self.assertAlmostEqual(out['fallback']['wusd'], 0.64)

    def test_v22_hero_compare_mode_banner_and_monthly_section(self):
        with tempfile.TemporaryDirectory() as temp:
            page = render.render(self.fixture(temp))
            for marker in (
                'class="mode-banner"',
                'class="hero-compare"',
                'id="hero-compare"',
                'id="monthly"',
                'id="monthly-chart"',
                'id="monthly-table"',
                "mode: 'weighted'",
                '實際扣抵額度（額度加權）',
                '3× 額度優惠省下',
            ):
                self.assertIn(marker, page)


if __name__ == '__main__':
    unittest.main()
