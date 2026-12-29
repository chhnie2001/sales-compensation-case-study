"""Reject ambiguous plan rules through the calculator CLI."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from generate_demo import make_data

ROOT = Path(__file__).resolve().parents[1]
EXPORTS = [
    f'{name}.{ext}'
    for name in ('accounts', 'credit_events', 'rep_calculation', 'shift_trace')
    for ext in ('json', 'csv')
] + ['plan_parameters.json', 'run_metadata.json']


class PlanRulesTests(unittest.TestCase):
    def run_fixture(self, mutate, error=None, source_rows=None):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            (root / 'source').mkdir()
            working = root / 'working'
            working.mkdir()
            data = make_data()
            (root / 'source/synthetic_data.json').write_text(json.dumps(data))
            mutate(data)
            (working / 'source_data.json').write_text(json.dumps(data))
            if source_rows is not None:
                (working / 'source_row_numbers.json').write_text(json.dumps(source_rows))
            sentinel = {name: f'keep old {name}'.encode() for name in EXPORTS}
            for name, payload in sentinel.items():
                (working / name).write_bytes(payload)
            result = subprocess.run(
                [sys.executable, str(ROOT / 'src/calculate.py')],
                env=dict(os.environ, CLIPBOARD_CASE_ROOT=path),
                capture_output=True, text=True, timeout=10,
            )
            if error is not None:
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(error, result.stderr)
                self.assertEqual({n: (working / n).read_bytes() for n in EXPORTS}, sentinel)
                return
            self.assertEqual(result.returncode, 0, result.stderr)
            return json.loads((working / 'rep_calculation.json').read_text())

    def test_conflicting_compensation_rates_in_either_order(self):
        for first, second in ((0.1, 0.2), (0.2, 0.1)):
            with self.subTest(first=first):
                def mutate(data):
                    table = data['5. Compensation']
                    table[1][2] = first
                    table.append([table[1][0], 2000, second, table[1][3], 0])
                self.run_fixture(mutate, "Duplicate role rule 'SMB Account Executive' in 5. Compensation: rows 2 and 7")

    def test_identical_compensation_rule_is_also_ambiguous(self):
        self.run_fixture(lambda d: d['5. Compensation'].append(d['5. Compensation'][1][:]),
                         'Duplicate role rule')

    def test_conflicting_ramp_terms(self):
        self.run_fixture(lambda d: d['4. Ramp Terms'].append(
            ['ENT Account Executive', '100% for first 30 days; 75% for next 30 days']),
            "Duplicate role rule 'ENT Account Executive' in 4. Ramp Terms: rows 3 and 6")

    def test_conflicting_ae_accelerator(self):
        def mutate(data):
            table = data['6. Accelerators']
            duplicate = table[1][:]
            duplicate[5] = 3
            table.append(duplicate)
        self.run_fixture(mutate, "Duplicate role rule 'SMB Account Executive' in 6. Accelerators: rows 2 and 6")

    def test_conflicting_am_spiff(self):
        def mutate(data):
            table = data['6. Accelerators']
            duplicate = table[3][:]
            duplicate[3] = 120
            table.append(duplicate)
        self.run_fixture(mutate, "Duplicate role rule 'SMB Account Manager' in 6. Accelerators: rows 4 and 6")

    def test_mapped_source_row_numbers(self):
        self.run_fixture(lambda d: d['6. Accelerators'].append(d['6. Accelerators'][1][:]),
                         'rows 12 and 34',
                         source_rows={'6. Accelerators': [1, 12, 15, 20, 25, 34]})

    def test_nonnumeric_accelerator_note_does_not_define_a_second_rule(self):
        default = self.run_fixture(lambda d: None)
        def mutate(data):
            data['6. Accelerators'].append(
                ['SMB Account Executive', 'explanatory note', None, 'see above', None, None, None, None, None])
        self.assertEqual(self.run_fixture(mutate), default)
        self.assertAlmostEqual(sum(r['commission_usd'] for r in default), 1164.80)
