"""Recompute the supplementary diagnostics and verify all Figure 5 evidence."""
from pathlib import Path
import sys,json,hashlib,unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
import engineering_rc2 as e

class Diagnostics(unittest.TestCase):
    def test_decisions_and_windows(self):
        r,(x,w,a,L)=e.go()
        self.assertEqual(json.loads(json.dumps(r)),json.loads((ROOT/'docs/engineering_rc2.json').read_text()))
        self.assertEqual(sum(a),67)
        self.assertEqual([sum(w[i]>L) for i in [0,60,120]],[25,11,8])
        self.assertEqual([sum((w[i]>L)&a) for i in [0,60,120]],[4,0,0])
        self.assertEqual(r['min_accepted_by_false_count'],[59,93,124])
        self.assertTrue(all(r['lines'][k+'_unique_second_all_cases_and_windows']==612 for k in ['anchor','fairlead']))
        self.assertEqual([z['case'] for z in r['miss_cases'] if z['pass']=='True'],['tes_013','tes_067'])
        self.assertEqual(r['test']['point_only_error_ids'],['tes_003'])
        self.assertAlmostEqual(r['uniform_idealized_accept_prob'],.5158022435)
        self.assertAlmostEqual(r['probability_sufficient_acceptances_if_zero_risk'],.7326035901)
    def test_fig5_hashes(self):
        out=ROOT/'docs/figures'
        m=json.loads((out/'figure5_provenance.json').read_text())
        self.assertEqual(set(m['outputs_sha256']),{'figure5_windows.'+s for s in ['png','pdf','svg']})
        for base,name in ((ROOT,'inputs_sha256'),(out,'outputs_sha256')):
            for filename,h in m[name].items():
                self.assertEqual(hashlib.sha256((base/filename).read_bytes()).hexdigest(),h,filename)
