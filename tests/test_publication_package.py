"""Integrity checks for the publication outputs and owner-supplied audit."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from importlib.util import spec_from_file_location,module_from_spec
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"tools"))
from verify_source_provenance import verify_file, validate_path, run

class PublicationTests(unittest.TestCase):
    def test_owner_raw_audit_agrees(self):
        raw_path=ROOT/"docs/audit_v091_raw_local.json"
        raw=json.loads(raw_path.read_text())
        tab=json.loads((ROOT/"docs/audit_v091_tabular.json").read_text())
        self.assertEqual(hashlib.sha256(raw_path.read_bytes()).hexdigest(),"1c7320f7a93284760ed0635e1801c31705bfb0e6ed119b083a6ca910c5aae950")
        self.assertEqual(raw["status"],"PASS")
        self.assertEqual(raw["raw_binary_cases_verified"],204)
        for k in tab:
            if k not in ("audit_level","raw_binary_cases_verified","unverified"):
                self.assertEqual(raw[k],tab[k],k)
    def test_all_figure_sources_and_outputs(self):
        folder=ROOT/"docs/figures"
        manifest=json.loads((folder/"figure_provenance.json").read_text())
        expected_stems={"figure1_protocol","figure2_test_decisions","figure3_risk_coverage","figure4_solver_cost","figureS1_design","figureS2_calibration"}
        expected={stem+"."+fmt for stem in expected_stems for fmt in ("pdf","svg","png")}
        self.assertEqual(set(manifest["outputs_sha256"]),expected)
        for name,h in manifest["inputs_sha256"].items():
            self.assertEqual(hashlib.sha256((ROOT/name).read_bytes()).hexdigest(),h,name)
        for name,h in manifest["outputs_sha256"].items():
            self.assertEqual(hashlib.sha256((folder/name).read_bytes()).hexdigest(),h,name)
    def test_source_verify_rejects_bad_bytes_and_unsafe_path(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);p=root/"file";p.write_bytes(b"fixture")
            h=hashlib.sha256(b"fixture").hexdigest()
            verify_file(root,"file",h)
            p.write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError,"SHA-256 mismatch"):verify_file(root,"file",h)
            with self.assertRaisesRegex(ValueError,"Unsafe manifest path"):validate_path(root,"../file")
    def test_source_verify_rejects_wrong_archive_before_setup(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);p=root/"wrong";p.write_bytes(b"not the original archive")
            with self.assertRaisesRegex(ValueError,"Source archive hash mismatch"):run(root,p,p,root)

if __name__=="__main__":unittest.main()
