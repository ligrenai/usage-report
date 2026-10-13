"""Exercise data-brief output with synthetic daily token records."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class BriefTests(unittest.TestCase):
    def run_brief(self, daily, by, write_file, extra=()):
        with tempfile.TemporaryDirectory() as directory:
            temporary = Path(directory)
            source = temporary / 'usage.json'
            source.write_text(json.dumps({
                'meta': {'provider': 'synthetic', 'accounts': ['fixture'],
                         'tz_offset_hours': 0, 'long_context_threshold': 272000},
                'daily': daily,
            }))
            command = [sys.executable, str(ROOT / 'scripts/brief.py'),
                       '--in', str(source), '--by', by, *extra]
            output = temporary / 'brief.md'
            if write_file:
                command += ['--out', str(output)]
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stderr, '')
            if write_file:
                self.assertEqual(result.stdout, f'wrote {output}\n')
                return output.read_text()
            return result.stdout

    def test_empty_daily_range_writes_complete_brief(self):
        for by in ('model', 'type'):
            for write_file in (False, True):
                with self.subTest(by=by, write_file=write_file):
                    brief = self.run_brief({}, by, write_file)
                    self.assertEqual(brief.splitlines()[0],
                                     '# Data brief: daily billable tokens vs. '
                                     '"one full weekly quota at API prices" '
                                     '(no daily token records, UTC+0)')
                    self.assertIn('## Chart rows.', brief)
                    self.assertIn('## Summary tiles (weighted by quota %)', brief)
                    self.assertIn('Footer text:', brief)

    def test_one_day_preserves_existing_header(self):
        daily = {'2026-10-01': {'fixture': {
            '_usage_pct': 10,
            'sample-model': {'input': 100, 'cached': 20, 'output': 30, 'usd': 1},
        }}}
        for by in ('model', 'type'):
            for write_file in (False, True):
                with self.subTest(by=by, write_file=write_file):
                    brief = self.run_brief(daily, by, write_file)
                    self.assertEqual(brief.splitlines()[0],
                                     '# Data brief: daily billable tokens vs. '
                                     '"one full weekly quota at API prices" '
                                     '(2026-10-01 .. 2026-10-01, UTC+0)')


    def test_mixed_selection_header_names_observed_days(self):
        daily = {'2026-10-01': {'fixture': {
            '_usage_pct': 10,
            'sample-model': {'input': 100, 'cached': 20, 'output': 30, 'usd': 1},
        }}}
        for by in ('model', 'type'):
            with self.subTest(by=by):
                brief = self.run_brief(daily, by, False,
                                       ('--days', '2026-09-30', '2026-10-01', '2026-10-02'))
                self.assertEqual(brief.splitlines()[0],
                                 '# Data brief: daily billable tokens vs. '
                                 '"one full weekly quota at API prices" '
                                 '(2026-10-01 .. 2026-10-01, UTC+0)')

    def test_unordered_selection_header_uses_chronological_bounds_and_preserves_rows(self):
        days = ('2026-10-03', '2026-10-01', '2026-10-02')
        daily = {day: {'fixture': {
            '_usage_pct': 10,
            'sample-model': {'input': 100, 'cached': 20, 'output': 30, 'usd': 1},
        }} for day in days}
        for by in ('model', 'type'):
            with self.subTest(by=by):
                brief = self.run_brief(daily, by, False, ('--days', *days))
                self.assertEqual(brief.splitlines()[0],
                                 '# Data brief: daily billable tokens vs. '
                                 '"one full weekly quota at API prices" '
                                 '(2026-10-01 .. 2026-10-03, UTC+0)')
                rows = [line.split('|')[1].strip() for line in brief.splitlines()
                        if line.startswith('| 2026-')]
                self.assertEqual(rows, ['2026-10-03', '2026-10-01', '2026-10-02'])

    def test_empty_model_table_has_seven_columns(self):
        brief = self.run_brief({}, 'model', False)
        table = [line for line in brief.splitlines() if line.startswith('|')]
        self.assertEqual(len(table), 2)
        self.assertEqual([len(line.split('|')[1:-1]) for line in table], [7, 7])

    def test_absent_selections_have_no_observation_rows(self):
        daily = {'2026-10-01': {'fixture': {
            '_usage_pct': 10,
            'sample-model': {'input': 100, 'cached': 20, 'output': 30, 'usd': 1},
        }}}
        cases = [({}, ('--days', '2026-10-02')),
                 (daily, ('--accounts', 'absent')),
                 (daily, ('--day-accounts', '2026-10-01=absent'))]
        for by in ('model', 'type'):
            for records, extra in cases:
                with self.subTest(by=by, extra=extra):
                    brief = self.run_brief(records, by, False, extra)
                    self.assertIn('(no daily token records, UTC+0)', brief.splitlines()[0])
                    table = [line for line in brief.splitlines() if line.startswith('|')]
                    self.assertEqual(len(table), 2)
                    self.assertNotIn('- all days:', brief)

    def test_zero_minimum_percentage_has_no_line_value(self):
        daily = {'2026-10-01': {'fixture': {
            '_usage_pct': 0,
            'sample-model': {'input': 100, 'cached': 20, 'output': 30, 'usd': 1},
        }}}
        for by in ('model', 'type'):
            with self.subTest(by=by):
                brief = self.run_brief(daily, by, False, ('--min-pct', '0'))
                rows = [line for line in brief.splitlines() if line.startswith('| 2026-10-01')]
                self.assertEqual(len(rows), 1)
                self.assertEqual([cell.strip() for cell in rows[0].split('|')][-3:-1],
                                 ['1', 'n/a'])

    def test_service_tiers_do_not_become_models_or_duplicate_usage(self):
        tokens = {'input': 1000000, 'cached': 200000, 'output': 300000, 'usd': 1}
        daily = {'2026-10-01': {'fixture': {
            '_usage_pct': 10, 'sample-model': tokens,
            '_service_tiers': {'standard': dict(tokens)},
        }}}
        for by in ('model', 'type'):
            with self.subTest(by=by):
                brief = self.run_brief(daily, by, False)
                self.assertNotIn('_service_tiers', brief)
                rows = [line for line in brief.splitlines() if line.startswith('| 2026-10-01')]
                self.assertEqual(len(rows), 1)
                cells = [cell.strip() for cell in rows[0].split('|')[1:-1]]
                self.assertEqual(cells[-4:], ['1', '10', '1', '$10'])
                if by == 'model':
                    self.assertEqual(cells[3], '1')
                else:
                    self.assertEqual(cells[3:6], ['1', '0', '0.3'])


if __name__ == '__main__':
    unittest.main()
