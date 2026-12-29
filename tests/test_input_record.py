"""Cross-check the archived verification report. The original input tree stays local."""
import unittest, hashlib, json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
class InputVerification(unittest.TestCase):
    def test_verified_input_record(self):
        p=ROOT/'docs/input_verification.json'
        self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),'2a0964c34ea7c4293909ac675c108d79b992f70714eef06d3270bac0577d88fd')
        r=json.loads(p.read_bytes())
        self.assertEqual(r['status'],'PASS')
        self.assertEqual(r['issues'],[])
        self.assertEqual(r['missing_work_decks'],[])
        for k,v in dict(issue_count=0,expected_cases=204,base_files_expected=76,base_files_verified=76,case_manifests_verified=204,patched_files_verified=612,work_decks_verified=204,legacy_deck_substitutions=1).items():
            self.assertEqual(r[k],v)
        for f in ('surrogate_smoke_v081','surrogate_remaining_v081','cal_smoke_v091','cal_rest_v091','test_v091'):
            run=json.loads((ROOT/'results'/f/'report.json').read_text())
            for key,field in [('executable','exe_sha256'),('source_archive','archive_sha256')]:
                self.assertEqual(r[key]['actual_sha256'],run[field])
                self.assertEqual(r[key]['status'],'MATCH')
                self.assertEqual(r[key]['actual_sha256'],r[key]['expected_sha256'])
