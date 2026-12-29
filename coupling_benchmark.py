"""Exploratory OpenFAST coupling benchmark. Same MD40 spatial discretization throughout.
Not a certification, physical validation, or prospective risk-control experiment.
"""
import argparse, csv, hashlib, json, platform, shutil, subprocess, sys, time, traceback
from pathlib import Path
import numpy as np
from benchmark import setup, mesh, diagnostic, FORCING, POSE, SEA
from paired import CASE, FST, MD, copy_inputs, replace_field, sha, csv_save, force
from replay import read_outb

VARIANTS={'tight':(3,0),'loose0':(1,0),'loose1':(1,1)}
# 2 screening blocks and 4 longer blocks: paired inputs within every block.
# Different seeds across long blocks, not independent samples within a time history.
SMOKE=[('sea_A',2,8,341927,60,20,('tight','loose0','loose1')),
       ('sea_B',4,14,782913,60,20,('loose1','loose0','tight'))]
EXTENDED=[('sea_A_s1',2,8,125321,300,60,('loose0','tight','loose1')),
          ('sea_A_s2',2,8,563293,300,60,('tight','loose1','loose0')),
          ('sea_B_s1',4,14,817433,300,60,('loose1','loose0','tight')),
          ('sea_B_s2',4,14,978223,300,60,('loose1','tight','loose0'))]

def configuration(files,kind,hs,tp,seed,duration):
    mode,corrections=VARIANTS[kind]
    fst=files[FST].decode(); sea=files[SEA].decode()
    for k,v in [('ModCoupling',mode),('NumCrctn',corrections),('TMax',duration)]:
        fst=replace_field(fst,k,v)
    for k,v in [('WaveMod',2),('WaveHs',hs),('WaveTp',tp),('WaveSeed(1)',seed)]:
        sea=replace_field(sea,k,v)
    return {FST:fst.encode(),SEA:sea.encode(),MD:mesh(files[MD].decode(),40).encode()}

def apply(root,manifest,files,kind,hs,tp,seed,duration):
    changes=configuration(files,kind,hs,tp,seed,duration)
    expected={CASE+'/'+n for n,b in changes.items() if hashlib.sha256(b).hexdigest()!=manifest[CASE+'/'+n]}
    for n,b in changes.items(): (root/CASE/n).write_bytes(b)
    actual={str(f.relative_to(root)):sha(f) for f in root.rglob('*') if f.is_file()}
    if set(actual)!=set(manifest) or {n for n in manifest if actual[n]!=manifest[n]}!=expected:
        raise ValueError('Unexpected input difference')
    return actual

def anchors(c,u):
    names=[f'ANCHTEN{i}' for i in range(1,4)]
    scales={'(N)':1.,'[N]':1.,'(kN)':1000.,'[kN]':1000.}
    a=np.column_stack([c[n]*scales[u[n]] for n in names])
    if (a<0).any() or not np.isfinite(a).all():raise ValueError('Invalid anchor magnitude')
    return a

def check_output(c,u,duration):
    t=c['Time'];expected=np.arange(round(duration/.0125)+1)*.0125
    if t.shape!=expected.shape or not np.allclose(t,expected,rtol=0,atol=1e-8):raise ValueError('Incomplete or unexpected time grid')
    for n in FORCING+POSE:
        if n not in c or not np.isfinite(c[n]).all():raise ValueError('Missing or nonfinite '+n)
    force(c,u,'md');anchors(c,u)

def compare_pair(candidate,reference,block,kind,duration,discard,wall,refwall):
    c,u=candidate;r,v=reference;check_output(c,u,duration);check_output(r,v,duration)
    t=r['Time'];
    if not np.array_equal(c['Time'],t):raise ValueError('Unequal time grids')
    if any(u[n]!=v[n] for n in FORCING+POSE):raise ValueError('Units differ')
    diffs={n:float(np.max(np.abs(c[n]-r[n]))) for n in FORCING}
    forcing_ok=all(x<=1e-6 for x in diffs.values())
    rows=[];poses=[]
    for window in (0,discard):
        mask=t>=window
        for quantity,a,b in [('fairlead',force(c,u,'md'),force(r,v,'md')),('anchor',anchors(c,u),anchors(r,v))]:
            for i in range(4):
                x=a[mask,i] if i<3 else a[mask].max(axis=1);y=b[mask,i] if i<3 else b[mask].max(axis=1)
                if y.max()<=0:raise ValueError('Nonpositive reference peak')
                rows.append(dict(block=block,variant=kind,start_s=window,end_s=duration,quantity=quantity,channel=f'line_{i+1}' if i<3 else 'system_max',peak_N=float(x.max()),ref_peak_N=float(y.max()),signed_peak_error_pct=float(100*(x.max()/y.max()-1)),rmse_N=float(np.sqrt(np.mean((x-y)**2))),max_ref_minus_candidate_N=float(np.max(y-x)),forcing_agrees=forcing_ok,max_forcing_difference=max(diffs.values()),wall_s=wall,ref_wall_s=refwall,speedup=refwall/wall,saving_pct=100*(1-wall/refwall)))
        for n in POSE:
            diff=c[n][mask]-r[n][mask];poses.append(dict(block=block,variant=kind,start_s=window,end_s=duration,channel=n,unit=u[n],rmse=float(np.sqrt(np.mean(diff**2))),max_abs_gap=float(np.max(np.abs(diff)))))
    peak=max(abs(q['signed_peak_error_pct']) for q in rows if q['start_s']==discard)
    trans=max(q['max_abs_gap'] for q in poses if q['start_s']==discard and q['unit']=='(m)')
    rot=max(q['max_abs_gap'] for q in poses if q['start_s']==discard and q['unit']=='(deg)')
    gate=dict(block=block,variant=kind,forcing_agrees=forcing_ok,peak_abs_error_pct=peak,max_translation_gap_m=trans,max_rotation_gap_deg=rot,saving_pct=100*(1-wall/refwall),peak_le_1pct=peak<=1,translation_le_0_1m=trans<=.1,rotation_le_0_1deg=rot<=.1,saving_ge_20pct=wall<=.8*refwall)
    return rows,poses,gate

def run(args):
    out=Path(args.out).resolve();out.mkdir(parents=True,exist_ok=False)
    work=Path(args.work).resolve();work.mkdir(parents=True,exist_ok=False)
    blocks=SMOKE if args.mode=='smoke' else EXTENDED
    rep={'status':'failed','scope':'exploratory coupling comparison, not physical validation or risk certification','mode':args.mode,'blocks':blocks,'variants':VARIANTS,'archive_sha256':sha(args.archive),'script_sha256':sha(__file__),'platform':platform.platform(),'python':sys.version,'runs':[],'gates':[]}
    rows=[];poses=[]
    def save():
        (out/'report.json').write_text(json.dumps(rep,indent=2)+'\n')
        if rows:csv_save(out/'metrics.csv',rows)
        if poses:csv_save(out/'pose.csv',poses)
        if rep['gates']:csv_save(out/'gates.csv',rep['gates'])
    try:
        original,manifest,files,_=setup(args.archive);exe=shutil.which(args.exe)
        if not args.prepare_only:
            if not exe or sha(exe)!=original['exe_sha256']:raise ValueError('Use identical OpenFAST binary to v0.3')
            rep['exe_sha256']=sha(exe);rep['version']=subprocess.check_output([exe,'-v'],text=True,stderr=subprocess.STDOUT)
        for block,hs,tp,seed,duration,discard,order in blocks:
            data={};walls={};statuses={}
            for kind in order:
                print(f'{block} / {kind}',flush=True)
                dest=out/block/kind;dest.mkdir(parents=True);root=work/block/kind
                q={'block':block,'variant':kind,'status':'failed','wall_s':None,'returncode':None};rep['runs'].append(q)
                try:
                    copy_inputs(Path(args.source).resolve(),root,manifest)
                    hashes=apply(root,manifest,files,kind,hs,tp,seed,duration)
                    (dest/'input_hashes.json').write_text(json.dumps(hashes,indent=2)+'\n')
                    case=root/CASE
                    for n in (FST,SEA,MD):shutil.copy2(case/n,dest/n)
                    if args.prepare_only:q['status']='prepared';continue
                    start=time.perf_counter()
                    with (dest/'solver.log').open('w') as f:
                        p=subprocess.run([exe,FST],cwd=case,stdout=f,stderr=subprocess.STDOUT,timeout=args.timeout)
                    q.update(wall_s=time.perf_counter()-start,returncode=p.returncode)
                    log=(dest/'solver.log').read_text(errors='replace');q.update(diagnostic(log))
                    q['warning_lines']=[l.strip() for l in log.splitlines() if 'warning:' in l.lower()]
                    if p.returncode!=0 or 'OpenFAST terminated normally' not in log:raise RuntimeError('Solver did not terminate normally')
                    shutil.copy2(case/(CASE+'.outb'),dest/'local.outb');c,u=read_outb((dest/'local.outb').read_bytes());check_output(c,u,duration)
                    q.update(status='completed' if q['ic_convergence_reported'] else 'completed_ic_unverified',output_sha256=sha(dest/'local.outb'),samples=len(c['Time']),mean_conv_iter=float(np.mean(c['ConvIter'])) if 'ConvIter' in c else None,max_conv_iter=float(np.max(c['ConvIter'])) if 'ConvIter' in c else None)
                    data[kind]=(c,u);walls[kind]=q['wall_s'];statuses[kind]=q['status']
                except Exception as e:q['error']=str(e);(dest/'traceback.txt').write_text(traceback.format_exc())
                finally:save()
            if 'tight' in data:
                for kind in ('loose0','loose1'):
                    if kind not in data:continue
                    try:
                        m,p,g=compare_pair(data[kind],data['tight'],block,kind,duration,discard,walls[kind],walls['tight'])
                        g['both_ic_verified']=statuses[kind]==statuses['tight']=='completed'
                        g['diagnostic_pass']=all(g[k] for k in ('both_ic_verified','forcing_agrees','peak_le_1pct','translation_le_0_1m','rotation_le_0_1deg','saving_ge_20pct'))
                        rows.extend(m);poses.extend(p);rep['gates'].append(g)
                    except Exception as e:rep.setdefault('comparison_errors',[]).append({'block':block,'variant':kind,'error':str(e)})
            save()
        desired='prepared' if args.prepare_only else 'completed'
        rep['status']=desired if all(q['status']==desired for q in rep['runs']) and (args.prepare_only or len(rep['gates'])==2*len(blocks)) else 'partial_or_ic_unverified'
    except Exception as e:rep['error']=str(e);(out/'traceback.txt').write_text(traceback.format_exc())
    finally:save();print(rep['status'],flush=True)
    return 0 if rep['status'] in ('completed','prepared') else 2

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--archive',default='MOOR-SAFE_results_v03.zip');p.add_argument('--source',default='work/openfast_01');p.add_argument('--mode',choices=('smoke','extended'),default='smoke');p.add_argument('--work',required=True);p.add_argument('--out',required=True);p.add_argument('--exe',default='openfast');p.add_argument('--timeout',type=int,default=3600);p.add_argument('--prepare-only',action='store_true');raise SystemExit(run(p.parse_args()))
