import sys,json,hashlib,zipfile,tempfile,unittest,contextlib,io
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'tools'))
import verify_moor_mac as v
import surrogate_campaign_v091 as sim
class MacCheck(unittest.TestCase):
 def test_original_and_standalone_patches_and_full_scan(self):
  with tempfile.TemporaryDirectory() as td, contextlib.redirect_stdout(io.StringIO()):
   root=Path(td)
   files={v.FST:b'  1 ModCoupling - mode\n  1 NumCrctn - corr\n 60 TMax - t\n',
          v.MD:''.join(f'{i} main 1 2 835.35 20 -\n' for i in [1,2,3]).encode(),
          v.SEA:b' 1 WaveMod - mode\n 3 WaveHs - height\n 7 WaveTp - period\n 123 WaveSeed(1) - seed\n 0 WaveDir - heading\n'}
   m={v.CASE+'/'+n:hashlib.sha256(b).hexdigest() for n,b in files.items()}
   base=root/'work/openfast_01'/v.CASE
   base.mkdir(parents=True)
   exe=root/'dummy.bin'
   exe.write_bytes(b'fixture only')
   archive=root/'v03.zip'
   with zipfile.ZipFile(archive,'w') as z:
    z.writestr(v.BASE+'report.json',json.dumps({'status':'completed','exe_sha256':v.digest(exe)}))
    z.writestr(v.BASE+'input_hashes.json',json.dumps(m))
    for n,b in files.items():
     z.writestr(v.BASE+n,b)
     (base/n).write_bytes(b)
   for d,c,h,t,seed in v.CASES:
    values=sim.changes(files,dict(hs_m=h,tp_s=t,seed=seed,heading_deg=0.0))
    self.assertEqual(values,v.patch(files,h,t,seed))
    rd=root/'results'/d/c
    wd=root/'work'/d/c/v.CASE
    rd.mkdir(parents=True)
    wd.mkdir(parents=True)
    for n,b in values.items():
     (rd/n).write_bytes(b)
     (wd/n).write_bytes(b)
    (rd/'input_hashes.json').write_text(json.dumps({v.CASE+'/'+n:hashlib.sha256(b).hexdigest() for n,b in values.items()}))
   with patch.object(v,'ARCH',v.digest(archive)),patch.object(v,'EXE',v.digest(exe)):
    def check():return v.check(root,archive,exe,base.parent,root/'work')
    r=check()
    self.assertEqual((r['status'],r['work_decks_verified'],r['case_manifests_verified'],r['patched_files_verified']),('PASS',204,204,612))
    wd.parent.rename(root/'removed')
    self.assertEqual(check()['status'],'PARTIAL')
    (rd/v.SEA).write_bytes(b'different')
    self.assertEqual(check()['status'],'CHECK_REQUIRED')
    archive.write_bytes(b'wrong')
    self.assertEqual(check()['status'],'INCOMPLETE')
