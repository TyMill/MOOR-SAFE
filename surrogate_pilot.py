"""Exploratory input-only surrogate feasibility campaign; not risk certification."""
import argparse, hashlib, itertools, json, platform, shutil, subprocess, sys, time, traceback
from pathlib import Path
import numpy as np
from benchmark import setup, diagnostic, SEA
from coupling_benchmark import configuration, anchors, check_output
from paired import CASE, FST, MD, copy_inputs, replace_field, sha, csv_save, force
from replay import read_outb

DURATION=300
WINDOWS=(0,60,120)
def design():
    # Fixed geometry, fixed 8 m/s steady wind; two independently specified wave seeds per condition.
    seeds=[3991609, 1509696, 4672982, 3596694, 2805571, 4167880, 9335001, 5793842, 1936673, 9762989, 3513974, 2738412, 5529962, 8769439, 3254374, 6375803, 7226037, 179209, 5142312, 7990062, 4249582, 9142097, 649037, 8519222]
    rows=[]
    for j,(hs,tp,heading) in enumerate(itertools.product((1.5,3.,4.5),(8.,12.),(0.,30.))):
        for k in range(2):
            rows.append(dict(case=f'c{j:02d}_s{k+1}',group=f'g{j:02d}',hs_m=hs,tp_s=tp,heading_deg=heading,wind_mps=8.,seed=int(seeds[2*j+k])))
    return rows

def select(mode):
    rows=design()
    smoke=[rows[0],rows[-1]]
    return smoke if mode=='smoke' else [r for r in rows if r not in smoke] if mode=='remaining' else rows

def changes(files,row):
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
    rows=select(args.mode)
    rep=dict(status='failed',scope='exploratory fixed-geometry OC4 surrogate pilot; no certification or extreme load inference',mode=args.mode,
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
    p.add_argument('--mode',choices=('smoke','remaining','full'),default='smoke')
    p.add_argument('--work',required=True);p.add_argument('--out',required=True)
    p.add_argument('--exe',default='openfast');p.add_argument('--timeout',type=int,default=3600)
    p.add_argument('--prepare-only',action='store_true')
    raise SystemExit(run(p.parse_args()))
