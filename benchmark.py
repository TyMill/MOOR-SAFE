"""Exploratory coupled cost/fidelity benchmark, not a design or convergence certification."""
import argparse, hashlib, json, re, shutil, subprocess, time, traceback, zipfile, platform, sys
from pathlib import Path
import numpy as np
from paired import BASE, CASE, FST, MD, MAP, ED, explicit_map, copy_inputs, replace_field, force, csv_save, sha
from replay import read_outb, parse_geometry
SEA='SeaState.dat'
KINDS=('map','md10','md20','md40')
FORCING=('Wind1VelX','Wind1VelY','Wind1VelZ','Wave1Elev')
POSE=('PtfmSurge','PtfmSway','PtfmHeave','PtfmRoll','PtfmPitch','PtfmYaw')
# Original benchmark twice with reversed order; two exploratory JONSWAP cases.
BLOCKS=[('base_r1',{},KINDS),('base_r2',{},KINDS[::-1]),('sea_A',{'WaveMod':2,'WaveHs':2,'WaveTp':8,'WaveSeed(1)':341927},('md20','map','md40','md10')),('sea_B',{'WaveMod':2,'WaveHs':4,'WaveTp':14,'WaveSeed(1)':782913},('md10','md40','map','md20'))]
def mesh(text,n):
    # Change only NumSegs on three known OC4 line records; BA remains -1.
    pattern=re.compile(r'^(\s*[123]\s+main\s+\d+\s+\d+\s+835\.35\s+)20(\s+-\s*)$',re.M)
    result,count=pattern.subn(lambda m:m[1]+str(n)+m[2],text)
    if count!=3: raise ValueError(f'Expected three original 20-segment line records, found {count}')
    return result

def diagnostic(log):
    m=re.findall(r'Fairlead tensions converged to\s+([\d.]+)%\s+after\s+([\d.]+)\s+seconds',log,re.I)
    return {'warnings':sum('warning:' in l.lower() for l in log.splitlines()),'linear_initializations':len(re.findall('Catenary solve of Line .*?unsuccessful',log)), 'ic_convergence_reported':bool(m),'ic_time_s':float(m[-1][1]) if m else None,'ic_tolerance_pct':float(m[-1][0]) if m else None}

def setup(archive):
    with zipfile.ZipFile(archive) as z:
        report=json.loads(z.read(BASE+'report.json')); manifest=json.loads(z.read(BASE+'input_hashes.json'))
        if report['status']!='completed': raise ValueError('Original run incomplete')
        files={n:z.read(BASE+n) for n in (FST,MD,MAP,ED,SEA)}
        for n,b in files.items():
            if hashlib.sha256(b).hexdigest()!=manifest[CASE+'/'+n]: raise ValueError('Input hash mismatch '+n)
    geom=parse_geometry(files[MD].decode(),files[FST].decode(),files[ED].decode())
    return report,manifest,files,geom

def configure(root,kind,changes,files,geom):
    case=root/CASE;expected=set()
    if kind=='map':
        (case/MAP).write_text(explicit_map(files[MAP].decode(),geom));s=files[FST].decode();s=replace_field(s,'CompMooring',1);s=replace_field(s,'MooringFile','"'+MAP+'"');(case/FST).write_text(s);expected.update({CASE+'/'+FST,CASE+'/'+MAP})
    elif kind in ('md10','md40'):
        (case/MD).write_text(mesh(files[MD].decode(),int(kind[2:])));expected.add(CASE+'/'+MD)
    elif kind!='md20': raise ValueError(kind)
    if changes:
        s=files[SEA].decode()
        for k,v in changes.items():s=replace_field(s,k,v)
        (case/SEA).write_text(s);expected.add(CASE+'/'+SEA)
    return expected

def compare(data,kind,refkind,block,wall,refwall):
    c,u=data[kind];r,v=data[refkind];t=r['Time']
    if len(t)!=4801 or abs(t[-1]-60)>1e-8 or not np.array_equal(c['Time'],t):raise ValueError('Time grid mismatch')
    if any(u[n]!=v[n] for n in FORCING+POSE):raise ValueError('Common channel unit mismatch')
    fg={n:float(np.max(abs(c[n]-r[n]))) for n in FORCING}
    a=force(c,u,'map' if kind=='map' else 'md'); b=force(r,v,'md');rows=[]
    for cutoff in (0,20):
        m=t>=cutoff
        for i in range(4):
            x=a[m,i] if i<3 else a[m].max(axis=1);y=b[m,i] if i<3 else b[m].max(axis=1)
            if y.max()<=0:raise ValueError('Nonpositive reference peak')
            rows.append(dict(block=block,variant=kind,reference=refkind,start_s=cutoff,channel=f'line_{i+1}' if i<3 else 'system_max',peak_N=float(x.max()),ref_peak_N=float(y.max()),signed_peak_error_pct=float(100*(x.max()/y.max()-1)),rmse_N=float(np.sqrt(np.mean((x-y)**2))),max_ref_minus_candidate_N=float(np.max(y-x)),wall_s=wall,ref_wall_s=refwall,speedup=refwall/wall,forcing_agrees=all(x<=1e-6 for x in fg.values()),max_forcing_difference=max(fg.values())))
    poses=[dict(block=block,variant=kind,reference=refkind,channel=n,unit=u[n],rmse=float(np.sqrt(np.mean((c[n]-r[n])**2))),max_abs_gap=float(np.max(abs(c[n]-r[n])))) for n in POSE]
    return rows,poses

def run(args):
    out=Path(args.out).resolve();out.mkdir(parents=True,exist_ok=False);work=Path(args.work).resolve();work.mkdir(parents=True,exist_ok=False)
    report={'status':'failed','scope':'exploratory 60 s cost/fidelity pilot; no physical validation, no risk guarantee','archive_sha256':sha(args.archive),'script_sha256':sha(__file__),'platform':platform.platform(),'python':sys.version,'runs':[],'blocks':BLOCKS};metrics=[];poses=[]
    try:
        original,manifest,files,geom=setup(args.archive);exe=shutil.which(args.exe)
        if not args.prepare_only:
            if not exe or sha(exe)!=original['exe_sha256']:raise ValueError('Use identical OpenFAST binary to v0.3')
            report['exe_sha256']=sha(exe);report['version']=subprocess.check_output([exe,'-v'],text=True,stderr=subprocess.STDOUT)
        for block,changes,order in BLOCKS[:1] if args.smoke else BLOCKS:
            data={};walls={}
            for kind in order:
                dest=out/block/kind;dest.mkdir(parents=True);root=work/block/kind; r={'block':block,'variant':kind,'status':'failed','wall_s':None,'returncode':None};report['runs'].append(r)
                print(f'{block} / {kind}',flush=True)
                try:
                    copy_inputs(Path(args.source).resolve(),root,manifest);expected=configure(root,kind,changes,files,geom)
                    actual={str(f.relative_to(root)):sha(f) for f in root.rglob('*') if f.is_file()}
                    if set(actual)!=set(manifest) or {n for n in manifest if actual[n]!=manifest[n]}!=expected:raise ValueError('Unexpected input differences')
                    (dest/'input_hashes.json').write_text(json.dumps(actual,indent=2)+'\n');case=root/CASE
                    for n in (FST,SEA,MAP if kind=='map' else MD):shutil.copy2(case/n,dest/n)
                    if args.prepare_only:r['status']='prepared';continue
                    start=time.perf_counter()
                    with (dest/'solver.log').open('w') as f:p=subprocess.run([exe,FST],cwd=case,stdout=f,stderr=subprocess.STDOUT,timeout=args.timeout)
                    r.update(wall_s=time.perf_counter()-start,returncode=p.returncode);log=(dest/'solver.log').read_text(errors='replace');r.update(diagnostic(log))
                    if p.returncode!=0 or 'OpenFAST terminated normally' not in log:raise RuntimeError('Solver did not terminate normally')
                    shutil.copy2(case/(CASE+'.outb'),dest/'local.outb');raw=(dest/'local.outb').read_bytes();ch,u=read_outb(raw);t=ch['Time'];force(ch,u,'map' if kind=='map' else 'md')
                    if len(t)!=4801 or abs(t[-1]-60)>1e-8:raise ValueError('Incomplete time series')
                    r.update(status='completed',output_sha256=sha(dest/'local.outb'),mean_conv_iter=float(np.mean(ch['ConvIter'])),max_conv_iter=float(np.max(ch['ConvIter'])))
                    data[kind]=(ch,u);walls[kind]=r['wall_s']
                    if kind!='map' and not r['ic_convergence_reported']:r['status']='completed_ic_unverified'
                except Exception as e:r['error']=str(e);(dest/'traceback.txt').write_text(traceback.format_exc())
                finally:(out/'report.json').write_text(json.dumps(report,indent=2)+'\n')
            if 'md40' in data:
                for kind in data:
                    if kind=='md40':continue
                    rows,pp=compare(data,kind,'md40',block,walls[kind],walls['md40']); states={r['variant']:r['status'] for r in report['runs'] if r['block']==block};
                    for row in rows:row.update(candidate_status=states[kind],reference_status=states['md40'])
                    metrics+=rows;poses+=pp
            if metrics:csv_save(out/'metrics.csv',metrics);csv_save(out/'pose.csv',poses)
        report['status']=('prepared' if all(r['status']=='prepared' for r in report['runs']) else 'partial') if args.prepare_only else ('completed' if all(r['status']=='completed' for r in report['runs']) else 'partial_or_ic_unverified')
    except Exception as e:report['error']=str(e);(out/'traceback.txt').write_text(traceback.format_exc())
    finally:(out/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(report['status'],flush=True)
    return 0 if report['status'] in ('completed','prepared') else 2
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--archive',default='MOOR-SAFE_results_v03.zip');p.add_argument('--source',default='work/openfast_01');p.add_argument('--work',default='work/benchmark_oc4_01');p.add_argument('--out',required=True);p.add_argument('--exe',default='openfast');p.add_argument('--timeout',type=int,default=1800);p.add_argument('--prepare-only',action='store_true');p.add_argument('--smoke',action='store_true');raise SystemExit(run(p.parse_args()))
