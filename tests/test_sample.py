"""Keep the public synthetic fixture tied to the checked-in price tables."""

import json
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FIELDS = ('usd', 'usd_standard', 'credits', 'credits_standard',
          'credits_fast', 'api_usd_from_credits')


class SamplePricingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sample = json.loads((ROOT / 'examples/usage.sample.json').read_text())
        cls.api = json.loads((ROOT / 'prices.json').read_text())
        cls.subscription = json.loads((ROOT / 'prices.subscription.json').read_text())

    @staticmethod
    def priced(tokens, rates):
        return ((tokens['input'] - tokens['cached']) * rates['input']
                + tokens['cached'] * rates['cached']
                + tokens['output'] * rates['output']) / 1_000_000

    def expected(self, account):
        models = [v for v in account.values() if isinstance(v, dict) and 'model' in v]
        self.assertEqual(len(models), 1, 'sample accounts use one model each')
        model = models[0]['model']
        api = self.api['models'][model]['short']
        credit = self.subscription['models'][model]['standard']
        reference = self.subscription['_api_reference_prices'][model]
        multiplier = self.subscription['models'][model]['fast_multiplier']
        result = dict.fromkeys(FIELDS, 0.0)
        for tier, tokens in account['_service_tiers'].items():
            api_usd = self.priced(tokens, api)
            standard_credits = self.priced(tokens, credit)
            factor = multiplier if tier == 'fast' else 1
            result['usd'] += api_usd
            result['usd_standard'] += api_usd
            result['credits_standard'] += standard_credits
            result['credits'] += standard_credits * factor
            result['credits_fast'] += standard_credits * factor if tier == 'fast' else 0
            result['api_usd_from_credits'] += self.priced(tokens, reference) * factor
        for field, expected in result.items():
            self.assertAlmostEqual(models[0][field], expected, places=6,
                                   msg=f'{model} model {field}')
        return result

    def test_daily_accounts_and_cycles_reprice_from_their_tokens(self):
        account_totals = {}
        for day in self.sample['daily'].values():
            for name, account in day.items():
                expected = self.expected(account)
                totals = account_totals.setdefault(name, dict.fromkeys(FIELDS, 0.0))
                for field in FIELDS:
                    totals[field] += expected[field]

        self.assertEqual(set(account_totals), set(self.sample['meta']['accounts']))
        cycle_totals = {name: dict.fromkeys(FIELDS, 0.0) for name in account_totals}
        for cycle in self.sample['cycles']:
            expected = self.expected(cycle['by_model'])
            for field in FIELDS:
                self.assertEqual(cycle[field], round(expected[field], 2),
                                 f"{cycle['account']} cycle {field}")
                cycle_totals[cycle['account']][field] += expected[field]
            pct = max(cycle['consumed_pct'], 1)
            for field, per_pct in [('usd', 'usd_per_pct'),
                                   ('usd_standard', 'usd_standard_per_pct'),
                                   ('credits', 'credits_per_pct'),
                                   ('api_usd_from_credits', 'api_usd_from_credits_per_pct')]:
                self.assertEqual(cycle[per_pct], round(expected[field] / pct, 2))

        for name, totals in account_totals.items():
            for field in FIELDS:
                self.assertAlmostEqual(totals[field], cycle_totals[name][field],
                                       places=6, msg=f'{name} account {field}')

    def test_complete_window_summary_and_capacity_per_percent(self):
        for model, summary in self.sample['summary']['per_model_full_window'].items():
            cycles = [c for c in self.sample['cycles'] if c['complete']
                      and model in c['by_model']]
            self.assertEqual(summary['windows'], len(cycles))
            for field, summary_field in [('usd', 'avg_usd_per_window'),
                                         ('credits', 'avg_credits_per_window'),
                                         ('credits_fast', 'avg_credits_fast_per_window')]:
                expected = sum(c[field] * 100 / c['consumed_pct'] for c in cycles) / len(cycles)
                self.assertEqual(summary[summary_field], round(expected, 2))

        for account, windows in self.sample['capacity'].items():
            for window in windows:
                for row in window['by_model_effort']:
                    for field, value in row['per_1_percent'].items():
                        self.assertEqual(value, round(row[field] / window['consumed_percent'], 3),
                                         f'{account} capacity {field}')


if __name__ == '__main__':
    unittest.main()
