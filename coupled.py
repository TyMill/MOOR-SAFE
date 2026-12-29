"""Reproduce an unchanged OpenFAST v5.0.0 OC4 regression case; no ML/replay yet."""
import argparse, csv, hashlib, json, os, platform, shutil, subprocess, sys, time, traceback
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parent
TAG='v5.0.0'
CASE='5MW_OC4Semi_WSt_WavesWN'
REL=Path('glue-codes/openfast')
SKIP={'ConvIter','ConvError','NumUJac'}

def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()

def command(args,log,cwd=None,timeout=3600):
    args=list(map(str,args));print(' '.join(args),flush=True)
    with log.open('a') as f:
        f.write('\n$ '+repr(args)+'\n');f.flush()
        p=subprocess.run(args,cwd=cwd,stdout=f,stderr=subprocess.STDOUT,timeout=timeout)
    if p.returncode: raise RuntimeError(f'exit {p.returncode}: {args[0]}; see {log}')

def capture(args,cwd=None):
    p=subprocess.run(list(map(str,args)),cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,check=True);return p.stdout.strip()

def get_repo(url,target,dirs,log):
    if not target.exists():
        command(['git','clone','--branch',TAG,'--depth','1','--filter=blob:none','--sparse',url,target],log)
    if capture(['git','rev-parse','HEAD'],target)!=capture(['git','rev-parse',TAG+'^{commit}'],target): raise ValueError(f'{target} is not on {TAG}')
    if capture(['git','status','--porcelain','--untracked-files=no'],target): raise ValueError(f'{target} has tracked modifications')
    command(['git','sparse-checkout','set',*dirs],log,cwd=target)
    return capture(['git','rev-parse','HEAD'],target)

def compare_arrays(test,ti,ref,ri):
    tn=ti['attribute_names'];rn=ri['attribute_names'];tu=ti['attribute_units'];ru=ri['attribute_units']
    if len(set(tn))!=len(tn) or len(set(rn))!=len(rn): raise ValueError('duplicate channels')
    tc=[n for n in tn if n not in SKIP];rc=[n for n in rn if n not in SKIP]
    if set(tc)!=set(rc) or 'Time' not in rc: raise ValueError('channel names differ')
    if test.shape[0]!=ref.shape[0] or not np.isfinite(test).all() or not np.isfinite(ref).all(): raise ValueError('incomplete or nonfinite output')
    t=test[:,tn.index('Time')];r=ref[:,rn.index('Time')]
    if len(t)<2 or np.any(np.diff(t)<=0) or not np.allclose(t,r,rtol=0,atol=1e-8) or abs(t[-1]-60)>.013: raise ValueError('time grid mismatch / truncated run')
    rows=[]
    # Pointwise 10^-3 relative and range-scale absolute tolerance (upstream v5 logic).
    for n in rc:
        i=tn.index(n);j=rn.index(n)
        if tu[i]!=ru[j]: raise ValueError(f'unit mismatch for {n}')
        x=test[:,i];y=ref[:,j];diff=x-y;atol=max(1e-6,10.**(np.floor(np.log10(np.ptp(y)+1e-12))-3))
        rows.append(dict(channel=n,unit=ru[j],reference_peak=float(np.max(np.abs(y))),local_peak=float(np.max(np.abs(x))),max_abs_error=float(np.max(np.abs(diff))),rmse=float(np.sqrt(np.mean(diff**2))),atol=float(atol),rtol=.001,passed=bool(np.all(np.isclose(x,y,rtol=.001,atol=atol)))))
    return rows

def run(args):
    out=Path(args.out).resolve();out.mkdir(parents=True,exist_ok=False)
    work=(ROOT/'work'/out.name).resolve();vendor=ROOT/'vendor';vendor.mkdir(exist_ok=True)
    log=out/'setup.log';report={'case':CASE,'tag':TAG,'status':'failed','platform':platform.platform(),'python':sys.version,'script_sha256':sha(__file__)}
    try:
        exe=shutil.which(args.exe) or (str(Path(args.exe).resolve()) if Path(args.exe).is_file() else None)
        if not exe: raise RuntimeError('OpenFAST executable not found. See README.')
        version=capture([exe,'-v']);report['openfast_version']=version;report['exe_sha256']=sha(exe)
        if '5.0.0' not in version: raise ValueError('OpenFAST version must be v5.0.0')
        report['rtest_commit']=get_repo('https://github.com/OpenFAST/r-test.git',vendor/'r-test',[str(REL/CASE),str(REL/'5MW_Baseline')],log)
        report['openfast_source_commit']=get_repo('https://github.com/OpenFAST/openfast.git',vendor/'openfast',['reg_tests/lib'],log)
        src=vendor/'r-test'/REL
        work.mkdir(parents=True,exist_ok=False)
        for name in (CASE,'5MW_Baseline'): shutil.copytree(src/name,work/name)
        case=work/CASE;native=case/f'{CASE}.outb';baseline=out/'reference.outb'
        if not native.exists() or native.stat().st_size<1000: raise ValueError('missing reference binary (check git LFS if applicable)')
        shutil.copy2(native,baseline);native.unlink();report['reference_sha256']=sha(baseline)
        controller=work/'5MW_Baseline/ServoData/DISCON_OC3';dll=controller.parent/'DISCON_OC3Hywind.dll'
        if dll.exists(): dll.unlink()
        # Compile from the same tagged r-test source with its own CMake project.
        command(['cmake','-S',controller,'-B',work/'controller_build','-DCMAKE_BUILD_TYPE=Release'],log)
        command(['cmake','--build',work/'controller_build','--config','Release'],log)
        command(['cmake','--install',work/'controller_build','--config','Release'],log)
        if not dll.is_file(): raise RuntimeError('controller install did not produce expected library')
        report['controller_sha256']=sha(dll)
        # Record all copied input files before running; preserve upstream FST unchanged.
        manifest={str(f.relative_to(work)):sha(f) for d in (case,work/'5MW_Baseline') for f in sorted(d.rglob('*')) if f.is_file()}
        (out/'input_hashes.json').write_text(json.dumps(manifest,indent=2)+'\n')
        for f in case.glob('*.dat'): shutil.copy2(f,out/f.name)
        shutil.copy2(case/f'{CASE}.fst',out/f'{CASE}.fst')
        start=time.perf_counter();command([exe,f'{CASE}.fst'],out/'solver.log',cwd=case,timeout=args.timeout);report['wall_s']=time.perf_counter()-start
        if not native.is_file(): raise RuntimeError('OpenFAST did not generate expected binary output')
        shutil.copy2(native,out/'local.outb');report['local_sha256']=sha(out/'local.outb')
        for f in case.glob('*.sum'): shutil.copy2(f,out/f.name)
        sys.path.insert(0,str(vendor/'openfast/reg_tests/lib'))
        from fast_io import load_binary_output
        x,xi,_=load_binary_output(str(out/'local.outb'));y,yi,_=load_binary_output(str(baseline))
        rows=compare_arrays(x,xi,y,yi)
        with (out/'channel_comparison.csv').open('w',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
        report.update(status='completed',n_channels=len(rows),n_passed=sum(r['passed'] for r in rows),all_channels_pass=all(r['passed'] for r in rows),samples=int(x.shape[0]))
    except Exception as e:
        report['error']=str(e);(out/'traceback.txt').write_text(traceback.format_exc())
    finally:
        (out/'report.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
    return 0 if report.get('all_channels_pass') else 2

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',required=True);p.add_argument('--exe',default='openfast');p.add_argument('--timeout',type=int,default=1800);sys.exit(run(p.parse_args()))
