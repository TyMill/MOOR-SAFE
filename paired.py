"""Exploratory paired OC4 run, preserving v0.3 inputs and using independent motions."""
import argparse, csv, hashlib, json, shutil, subprocess, time, traceback, zipfile, re
from pathlib import Path
import numpy as np
from replay import read_outb, parse_geometry
from coupled import CASE, sha

BASE='results/openfast_01/'
MD='NRELOffshrBsline5MW_OC4DeepCwindSemi_MoorDyn.dat'
MAP='NRELOffshrBsline5MW_OC4DeepCwindSemi_MAP.dat'
ED='NRELOffshrBsline5MW_OC4DeepCwindSemi_ElastoDyn.dat'
FST=CASE+'.fst'

def replace_field(text,key,val):
    p=re.compile(r'^(\s*)\S+(\s+'+re.escape(key)+r'\s+.*)$',re.M)
    s,n=p.subn(lambda m:m[1]+str(val)+m[2],text)
    if n!=1: raise ValueError(f'Expected exactly one {key}, found {n}')
    return s

def explicit_map(original,geom):
    # Use official MAP dictionary/solver options, explicitly align all line IDs and coordinates to MD.
    a,b,c,d=re.split(r'(?=^[-]+ (?:NODE PROPERTIES|LINE PROPERTIES|SOLVER OPTIONS))',original,flags=re.M)
    head=lambda x:'\n'.join(x.splitlines()[:3])+'\n'
    nodes=[];lines=[]
    for l in geom['lines']:
        i=l['id']; j=2*i-1;k=j+1
        nodes.extend([f'{j} fix '+ ' '.join(map(str,l['anchor']))+' 0 0 # # #',f'{k} Vessel '+' '.join(map(str,l['fair']))+' 0 0 # # #'])
        lines.append(f'{i} Material {l["length"]} {j} {k} tension_fair tension_anch')
    opts='\n'.join(x for x in d.splitlines() if not x.strip().lower().startswith('repeat'))+'\n'
    return a+head(b)+'\n'.join(nodes)+'\n'+head(c)+'\n'.join(lines)+'\n'+opts

def copy_inputs(src,dst,manifest):
    for name,h in manifest.items():
        p=Path(name)
        if p.is_absolute() or '..' in p.parts: raise ValueError('Unsafe manifest path')
        f=src/p
        if not f.is_file() or sha(f)!=h: raise ValueError(f'Input missing or changed: {f}')
        target=dst/p;target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(f,target)

def force(ch,u,kind):
    names=[f'T[{i}]' if kind=='map' else f'FAIRTEN{i}' for i in range(1,4)]
    if not all(n in ch for n in names): raise ValueError(f'Missing expected {kind} fairlead channels; available: {list(ch)}')
    scale={'(N)':1.,'[N]':1.,'(kN)':1000.,'[kN]':1000.}
    a=np.column_stack([ch[n]*scale[u[n]] for n in names])
    if (a<0).any(): raise ValueError('Negative force magnitude')
    return a

def evaluate(low,high):
    lc,lu=low;hc,hu=high;t=hc['Time']
    if not np.allclose(lc['Time'],t,rtol=0,atol=1e-8) or len(t)!=4801 or abs(t[-1]-60)>1e-8: raise ValueError('Time grid mismatch')
    forcing={}
    for n in ('Wind1VelX','Wind1VelY','Wind1VelZ','Wave1Elev'):
        if lu[n]!=hu[n]: raise ValueError(f'Forcing unit mismatch {n}')
        forcing[n]=float(np.max(np.abs(lc[n]-hc[n])))
    a=force(lc,lu,'map');b=force(hc,hu,'md')
    rows=[]
    for cutoff in (0,20):
        m=t>=cutoff
        for i in range(4):
            x=a[m,i] if i<3 else a[m].max(axis=1);y=b[m,i] if i<3 else b[m].max(axis=1)
            rows.append(dict(start_s=cutoff,channel=f'line_{i+1}' if i<3 else 'system_max',map_peak_N=float(x.max()),md_peak_N=float(y.max()),peak_ratio=float(y.max()/x.max()),rmse_N=float(np.sqrt(np.mean((x-y)**2))),max_signed_gap_N=float(np.max(y-x))))
    pose=[]
    for n in ('PtfmSurge','PtfmSway','PtfmHeave','PtfmRoll','PtfmPitch','PtfmYaw'):
        if lu[n]!=hu[n]: raise ValueError(f'Pose units mismatch {n}')
        diff=hc[n]-lc[n];pose.append(dict(channel=n,unit=lu[n],rmse=float(np.sqrt(np.mean(diff**2))),max_abs_gap=float(np.max(abs(diff)))))
    return t,a,b,rows,pose,forcing

def csv_save(p,rows):
    with p.open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def run(args):
    out=Path(args.out).resolve();out.mkdir(parents=True,exist_ok=False)
    status={'status':'failed','scope':'exploratory paired solver comparison; not design certification','script_sha256':sha(__file__),'runs':{}}
    try:
        with zipfile.ZipFile(args.archive) as z:
            report=json.loads(z.read(BASE+'report.json'));manifest=json.loads(z.read(BASE+'input_hashes.json'))
            if report['status']!='completed': raise ValueError('Original run incomplete')
            for n in (FST,MD,MAP,ED):
                if hashlib.sha256(z.read(BASE+n)).hexdigest()!=manifest[CASE+'/'+n]: raise ValueError(f'Archived input hash mismatch {n}')
            geom=parse_geometry(z.read(BASE+MD).decode(),z.read(BASE+FST).decode(),z.read(BASE+ED).decode());original=z.read(BASE+MAP).decode()
        status['source_archive_sha256']=sha(args.archive);status['original_exe_sha256']=report['exe_sha256']
        exe=shutil.which(args.exe) or (str(Path(args.exe).resolve()) if Path(args.exe).is_file() else None)
        if not args.prepare_only:
            if not exe: raise ValueError('OpenFAST executable not found')
            status['exe_sha256']=sha(exe);status['version']=subprocess.check_output([exe,'-v'],text=True,stderr=subprocess.STDOUT)
            if status['exe_sha256']!=report['exe_sha256']: raise ValueError('Executable changed since v0.3; use the same binary')
        work=Path(args.work).resolve();work.mkdir(parents=True,exist_ok=False)
        for kind in ('map','md'):
            root=work/kind;copy_inputs(Path(args.source).resolve(),root,manifest);case=root/CASE
            if kind=='map':
                (case/MAP).write_text(explicit_map(original,geom));f=case/FST;s=f.read_text();s=replace_field(s,'CompMooring',1);s=replace_field(s,'MooringFile','"'+MAP+'"');f.write_text(s)
            dest=out/kind;dest.mkdir();shutil.copy2(case/FST,dest/FST);shutil.copy2(case/(MAP if kind=='map' else MD),dest/(MAP if kind=='map' else MD))
            actual={str(f.relative_to(root)):sha(f) for f in root.rglob('*') if f.is_file()}
            changed={n for n in manifest if actual.get(n)!=manifest[n]};expected={CASE+'/'+FST,CASE+'/'+MAP} if kind=='map' else set()
            if changed!=expected or set(actual)!=set(manifest): raise ValueError(f'Unexpected changes {kind}: {changed}')
            (dest/'input_hashes.json').write_text(json.dumps(actual,indent=2)+'\n')
        if args.prepare_only: status['status']='prepared';return 0
        for kind in ('map','md'):
            case=work/kind/CASE;dest=out/kind;start=time.perf_counter();r={'status':'failed'};status['runs'][kind]=r
            with (dest/'solver.log').open('w') as f:p=subprocess.run([exe,FST],cwd=case,stdout=f,stderr=subprocess.STDOUT,timeout=args.timeout)
            r.update(wall_s=time.perf_counter()-start,returncode=p.returncode)
            if p.returncode!=0 or 'OpenFAST terminated normally' not in (dest/'solver.log').read_text(errors='replace'): raise RuntimeError(f'{kind} solver failed; see log')
            shutil.copy2(case/(CASE+'.outb'),dest/'local.outb');r.update(status='completed',output_sha256=sha(dest/'local.outb'))
            for f in case.glob('*.sum'):shutil.copy2(f,dest/f.name)
        low=read_outb((out/'map/local.outb').read_bytes());high=read_outb((out/'md/local.outb').read_bytes())
        for k,(ch,u) in [('map',low),('md',high)]: (out/k/'channels.json').write_text(json.dumps(u,indent=2)+'\n')
        t,a,b,rows,pose,forcing=evaluate(low,high);csv_save(out/'metrics.csv',rows);csv_save(out/'pose.csv',pose)
        np.savetxt(out/'trace.csv',np.column_stack([t,a,b]),delimiter=',',header='time_s,L1_map_N,L2_map_N,L3_map_N,L1_md_N,L2_md_N,L3_md_N',comments='')
        status.update(status='completed',forcing_max_abs_diff=forcing,forcing_agrees=all(v<=1e-6 for v in forcing.values()),single_pair_wall_ratio=status['runs']['md']['wall_s']/status['runs']['map']['wall_s'])
        return 0
    except Exception as e:
        status['error']=str(e);(out/'traceback.txt').write_text(traceback.format_exc());return 2
    finally:
        (out/'report.json').write_text(json.dumps(status,indent=2)+'\n');print(json.dumps(status,indent=2))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--archive',default='MOOR-SAFE_results_v03.zip');p.add_argument('--source',default='work/openfast_01');p.add_argument('--work',default='work/paired_oc4_01');p.add_argument('--out',required=True);p.add_argument('--exe',default='openfast');p.add_argument('--timeout',type=int,default=1800);p.add_argument('--prepare-only',action='store_true');raise SystemExit(run(p.parse_args()))
