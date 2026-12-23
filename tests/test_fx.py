"""Exercise exchange-rate input and report preservation through the calculator CLI."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from generate_demo import make_data

ROOT = Path(__file__).resolve().parents[1]
FX = '3. Exchange Rates'
EXPORTS = [
    f'{name}.{ext}'
    for name in ('accounts', 'credit_events', 'rep_calculation', 'shift_trace')
    for ext in ('json', 'csv')
] + ['plan_parameters.json', 'run_metadata.json']


class FxTests(unittest.TestCase):
    def run_fixture(self, mutate, error=None):
        with tempfile.TemporaryDirectory() as path:
            root = Path(path)
            (root / 'source').mkdir()
            working = root / 'working'
            working.mkdir()
            data = make_data()
            (root / 'source/synthetic_data.json').write_text(json.dumps(data))
            mutate(data)
            (working / 'source_data.json').write_text(json.dumps(data))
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

    def test_duplicate_fx_rows_are_rejected_in_either_order(self):
        for first, second in ((0.8, 0.9), (0.9, 0.8)):
            with self.subTest(first=first):
                def mutate(data):
                    data[FX][2][2] = first
                    data[FX].append(['GB', 'GBP', second])
                self.run_fixture(mutate, 'Duplicate FX country code GB in rows 3 and 4')

    def test_normalized_duplicate_country_is_rejected(self):
        self.run_fixture(lambda data: data[FX].append([' gb ', 'GBP', 0.9]),
                         'Duplicate FX country code GB')

    def test_normalized_valid_country_keys_keep_local_payouts(self):
        default = self.run_fixture(lambda data: None)

        def mutate(data):
            data[FX][2][0] = ' gB '
            for row in data['2. HR Export'][1:]:
                if row[-1] == 'GB':
                    row[-1] = ' gb '

        actual = self.run_fixture(mutate)
        self.assertEqual(actual, default)
        self.assertEqual(
            sorted(round(rep['commission_local'], 2) for rep in actual if rep['currency'] == 'GBP'),
            [23.52, 96.00],
        )

    def test_bad_rates_leaving_prior_exports_intact(self):
        for rate in (0, -1, float('nan'), float('inf'), -float('inf'), True, '0.8', None, 10**400):
            with self.subTest(rate=rate):
                self.run_fixture(lambda data: data[FX][2].__setitem__(2, rate),
                                 'must be a finite positive number')

    def test_missing_lookup_and_invalid_country_or_currency(self):
        self.run_fixture(lambda data: data[FX].pop(), 'Missing FX rate for GB referenced by HR row')
        for value in (' ', None, 123):
            with self.subTest(value=value):
                self.run_fixture(lambda data: data[FX][2].__setitem__(0, value),
                                 'Missing or invalid FX country code in exchange-rate row 3')
        self.run_fixture(lambda data: data['2. HR Export'][1].__setitem__(-1, ''),
                         'Missing or invalid FX country code in HR row')
        self.run_fixture(lambda data: data[FX][2].__setitem__(1, ' '),
                         'Missing or invalid FX currency code for GB')

    def test_usd_destination_must_have_unit_fx_rate(self):
        for currency, rate in (('USD', 0.8), (' usd ', 1.2), ('Usd', 0.999)):
            with self.subTest(currency=currency, rate=rate):
                def mutate(data):
                    data[FX][2][1:] = [currency, rate]
                self.run_fixture(mutate, 'must equal 1 when destination currency is USD')

    def test_unit_rate_usd_destination_keeps_usd_payouts(self):
        def mutate(data):
            data[FX][2][1:] = ['USD', 1.0]

        reps = self.run_fixture(mutate)
        self.assertTrue(all(rep['currency'] == 'USD' for rep in reps))
        self.assertTrue(all(rep['commission_local'] == rep['commission_usd'] for rep in reps))
        self.assertEqual(round(sum(rep['commission_local'] for rep in reps), 2), 1164.80)

    def test_local_conversion_overflow_leaves_prior_exports_intact(self):
        self.run_fixture(lambda data: data[FX][2].__setitem__(2, 1e308),
                         'Non-finite local commission')
