"""Audit hashes against the exact synthetic files used by the CLI."""
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from generate_demo import make_data

ROOT = Path(__file__).resolve().parents[1]


class ProvenanceTests(unittest.TestCase):
    def test_working_and_archived_inputs_are_fingerprinted_separately(self):
        for edit_credit in (False, True):
            with self.subTest(edit_credit=edit_credit), tempfile.TemporaryDirectory() as path:
                run = Path(path)
                (run / 'source').mkdir()
                (run / 'working').mkdir()
                data = make_data()
                archived = (json.dumps(data, indent=2) + '\n').encode('utf-8')
                if edit_credit:
                    data['10. Billing Export'][1][3] = 75
                working = (json.dumps(data, indent=2) + '\n').encode('utf-8')
                (run / 'source/synthetic_data.json').write_bytes(archived)
                (run / 'working/source_data.json').write_bytes(working)
                result = subprocess.run(
                    [sys.executable, str(ROOT / 'src/calculate.py')],
                    env=dict(os.environ, CLIPBOARD_CASE_ROOT=str(run)),
                    capture_output=True, text=True, timeout=10,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                meta = json.loads((run / 'working/run_metadata.json').read_text())
                self.assertEqual(meta['source_sha256'], hashlib.sha256(archived).hexdigest())
                self.assertEqual(meta['calculation_input'], 'working/source_data.json')
                self.assertEqual(meta['calculation_input_sha256'], hashlib.sha256(working).hexdigest())
                self.assertEqual(meta['calculation_input_matches_source'], not edit_credit)
                accounts = json.loads((run / 'working/accounts.json').read_text())
                account = next(x for x in accounts if x['crm_account_id'] == 'SYN-B')
                self.assertEqual(account['approved_month_credits'], 75 if edit_credit else 50)
