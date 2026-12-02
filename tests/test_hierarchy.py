"""Synthetic hierarchy controls exercised through the calculation CLI."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from generate_demo import make_data

ROOT = Path(__file__).resolve().parents[1]


class HierarchyTests(unittest.TestCase):
    def run_engine(self, managers, manager_only=False):
        with tempfile.TemporaryDirectory() as directory:
            run = Path(directory)
            (run / 'working').mkdir()
            (run / 'source').mkdir()
            data = make_data()
            roster = data['1. Sales Roster']
            hr = data['2. HR Export']
            if manager_only:
                roster.append(['Demo Sales Lead 2', 'H6', 'O6'])
                hr.append(['H6', 'Head of Sales & AM', '2025-01-01', None,
                           '2025-01-01', None, 'US'])
                for row in hr[1:5]:
                    row[5] = None
            for row in hr[1:]:
                if row[0] in managers:
                    row[5] = managers[row[0]]

            source = json.dumps(data)
            (run / 'source/synthetic_data.json').write_text(source)
            (run / 'working/source_data.json').write_text(source)
            result = subprocess.run(
                [sys.executable, '-O', str(ROOT / 'src/calculate.py'), '--month', '2026-06'],
                env=dict(os.environ, CLIPBOARD_CASE_ROOT=str(run)),
                capture_output=True, text=True, timeout=5,
            )
            return result, (run / 'working/rep_calculation.json').exists()

    def test_reachable_cycle_fails_even_with_python_optimizations(self):
        result, payouts = self.run_engine({'H5': 'H1'})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Manager cycle: H1 -> H5 -> H1', result.stderr)
        self.assertFalse(payouts)

    def test_manager_only_cycle_fails_before_export(self):
        result, payouts = self.run_engine({'H5': 'H6', 'H6': 'H5'}, manager_only=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Manager cycle: H5 -> H6 -> H5', result.stderr)
        self.assertFalse(payouts)

    def test_self_cycle_fails(self):
        result, payouts = self.run_engine({'H5': 'H5'})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Manager cycle: H5 -> H5', result.stderr)
        self.assertFalse(payouts)

    def test_external_manager_still_ends_rollup(self):
        result, payouts = self.run_engine({'H5': 'OUTSIDE-ROSTER'})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(payouts)
        self.assertIn('Current-plan reconstructed USD 1164.8', result.stdout)
