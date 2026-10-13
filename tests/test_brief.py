"""Exercise data-brief output with synthetic daily token records."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class BriefTests(unittest.TestCase):
    def run_brief(self, daily, by, write_file):
        with tempfile.TemporaryDirectory() as directory:
            temporary = Path(directory)
            source = temporary / 'usage.json'
            source.write_text(json.dumps({
                'meta': {'provider': 'synthetic', 'accounts': ['fixture'],
                         'tz_offset_hours': 0, 'long_context_threshold': 272000},
                'daily': daily,
            }))
            command = [sys.executable, str(ROOT / 'scripts/brief.py'),
                       '--in', str(source), '--by', by]
            output = temporary / 'brief.md'
            if write_file:
                command += ['--out', str(output)]
            result = subprocess.run(command, capture_output=True, text=True,
                                    timeout=10)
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


if __name__ == '__main__':
    unittest.main()
