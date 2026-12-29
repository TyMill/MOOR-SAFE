"""Exploratory input-only surrogate feasibility campaign; not risk certification."""
import argparse, hashlib, itertools, json, platform, shutil, subprocess, sys, time, traceback
from pathlib import Path
import numpy as np
from benchmark import setup, diagnostic, SEA
from coupling_benchmark import configuration, anchors, check_output
from paired import CASE, FST, MD, copy_inputs, replace_field, sha, csv_save, force
from replay import read_outb

LEGACY_SCRIPT_SHA256="300168e391a16003b59f54be802dea855204cc389988a13eeb9b4e24aaa0919c"
DURATION=300
WINDOWS=(0,60,120)
DESIGN_PATH=Path(__file__).with_name('design_v091.json')
def design():
    return json.loads(DESIGN_PATH.read_text())

def select(mode,shard=0,shards=1):
    if not 0<=shard<shards: raise ValueError('Invalid shard')
    rows=design(); cal=[r for r in rows if r['partition']=='calibration']; test=[r for r in rows if r['partition']=='test']
    subset={'smoke':cal[:2],'calibration':cal[2:],'test':test}[mode]
    return subset[shard::shards]

def changes(files,row):
    if row['heading_deg']!=0:raise ValueError('OC4 QTF directional coverage: only 0 deg allowed in this campaign')
    result=configuration(files,'tight',row['hs_m'],row['tp_s'],row['seed'],DURATION)
    result[SEA]=replace_field(result[SEA].decode(),'WaveDir',row['heading_deg']).encode()
    return result

def summary(c,u,row):
    check_output(c,u,DURATION)
    t=c['Time']; f=force(c,u,'md'); a=anchors(c,u)
    if not np.isfinite(f).all() or not np.isfinite(a).all():raise ValueError('Nonfinite forces')
    results=[]
    for cutoff in WINDOWS:
        m=t>=cutoff
        q=dict(row,start_s=cutoff,end_s=DURATION,samples=int(m.sum()))
        for label,arr in [('fairlead',f),('anchor',a)]:
            for i in range(3):q[f'{label}_{i+1}_peak_N']=float(arr[m,i].max())
            q[f'{label}_system_peak_N']=float(arr[m].max())
        q['surge_max_abs_m']=float(np.abs(c['PtfmSurge'][m]).max())
        q['pitch_max_abs_deg']=float(np.abs(c['PtfmPitch'][m]).max())
        q['wind_x_mean_mps']=float(c['Wind1VelX'][m].mean())
        results.append(q)
    return results

def run(args):
    out=Path(args.out).resolve();out.mkdir(parents=True,exist_ok=False)
    work=Path(args.work).resolve();work.mkdir(parents=True,exist_ok=False)
    rows=select(args.mode,args.shard,args.shards)
    if not rows: raise ValueError("Empty shard")
    rep=dict(status='failed',scope='prospective synthetic-domain short-window load screening; no physical certification',mode=args.mode,campaign_version='0.9.1',design_sha256=sha(DESIGN_PATH),shard=args.shard,shards=args.shards,
             duration_s=DURATION,windows_s=WINDOWS,design=rows,archive_sha256=sha(args.archive),script_sha256=sha(__file__),platform=platform.platform(),python=sys.version,runs=[])
    metrics=[]
    def save():
        (out/'report.json').write_text(json.dumps(rep,indent=2)+'\n')
        if metrics:csv_save(out/'targets.csv',metrics)
    csv_save(out/'design.csv',rows)
    try:
        orig,manifest,files,_=setup(args.archive);exe=shutil.which(args.exe)
        if not args.prepare_only:
            if not exe or sha(exe)!=orig['exe_sha256']:raise ValueError('Use identical OpenFAST binary to v0.3')
            rep['exe_sha256']=sha(exe)
            rep['version']=subprocess.check_output([exe,'-v'],text=True,stderr=subprocess.STDOUT)
        for row in rows:
            name=row['case']; print(name,row,flush=True)
            folder=out/name;folder.mkdir();w=work/name
            q=dict(row,status='failed',wall_s=None,returncode=None)
            rep['runs'].append(q)
            try:
                copy_inputs(Path(args.source).resolve(),w,manifest)
                patch=changes(files,row)
                expected={CASE+'/'+n for n,b in patch.items() if hashlib.sha256(b).hexdigest()!=manifest[CASE+'/'+n]}
                for n,b in patch.items():(w/CASE/n).write_bytes(b)
                actual={str(f.relative_to(w)):sha(f) for f in w.rglob('*') if f.is_file()}
                if set(actual)!=set(manifest) or {n for n in manifest if actual[n]!=manifest[n]}!=expected:raise ValueError('Unexpected input differences')
                (folder/'input_hashes.json').write_text(json.dumps(actual,indent=2)+'\n')
                case=w/CASE
                for n in patch:shutil.copy2(case/n,folder/n)
                if args.prepare_only:q['status']='prepared';continue
                start=time.perf_counter()
                with (folder/'solver.log').open('w') as f:
                    p=subprocess.run([exe,FST],cwd=case,stdout=f,stderr=subprocess.STDOUT,timeout=args.timeout)
                q.update(wall_s=time.perf_counter()-start,returncode=p.returncode)
                log=(folder/'solver.log').read_text(errors='replace');q.update(diagnostic(log))
                q['warning_lines']=[l.strip() for l in log.splitlines() if 'warning:' in l.lower()]
                if p.returncode!=0 or 'OpenFAST terminated normally' not in log:raise RuntimeError('Solver did not terminate normally')
                shutil.copy2(case/(CASE+'.outb'),folder/'local.outb')
                c,u=read_outb((folder/'local.outb').read_bytes());targets=summary(c,u,row)
                q.update(output_sha256=sha(folder/'local.outb'),samples=len(c['Time']))
                if not q['ic_convergence_reported']:raise ValueError('Initial-condition convergence unverified')
                q['status']='completed';metrics.extend(targets)
            except Exception as e:
                q['error']=str(e);(folder/'traceback.txt').write_text(traceback.format_exc())
                if (folder/'solver.log').is_file():
                    log=(folder/'solver.log').read_text(errors='replace')
                    q['solver_log_tail']=log.splitlines()[-100:]
                    q['error_lines']=[l.strip() for l in log.splitlines() if any(k in l.lower() for k in ('fatal','error','abort','wamit','qtf'))]
                if not args.keep_going:break
            finally:save()
        desired='prepared' if args.prepare_only else 'completed'
        rep['status']=desired if len(rep['runs'])==len(rows) and all(q['status']==desired for q in rep['runs']) else 'partial'
    except Exception as e:rep['error']=str(e);(out/'traceback.txt').write_text(traceback.format_exc())
    finally:save();print(rep['status'],flush=True)
    return 0 if rep['status'] in ('completed','prepared') else 2

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--archive',default='MOOR-SAFE_results_v03.zip')
    p.add_argument('--source',default='work/openfast_01')
    p.add_argument('--mode',choices=('smoke','calibration','test'),default='smoke')
    p.add_argument('--work',required=True);p.add_argument('--out',required=True)
    p.add_argument('--exe',default='openfast');p.add_argument('--timeout',type=int,default=3600)
    p.add_argument('--shard',type=int,default=0);p.add_argument('--shards',type=int,default=1)
    p.add_argument('--keep-going',action='store_true',help='Continue after failed cases (default: stop)')
    p.add_argument('--prepare-only',action='store_true')
    raise SystemExit(run(p.parse_args()))
