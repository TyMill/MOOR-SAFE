"""Exploratory one-way OC4 motion replay from archived OpenFAST v5 ID=3 output.
Not a coupled QS rerun, not independent validation, not a screening cost estimate.
"""
import argparse, csv, hashlib, io, json, re, struct, time, zipfile
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation

BASE='results/openfast_01/'
def digest(b): return hashlib.sha256(b).hexdigest()
def read_outb(b):
    fmt,nc,nt=struct.unpack_from('<hii',b)
    if fmt!=3 or not (1<=nc<=10000 and 2<=nt<=10000000): raise ValueError('Only little-endian OpenFAST uncompressed ID 3 is supported')
    t0,dt=struct.unpack_from('<dd',b,10); dl,=struct.unpack_from('<i',b,26)
    if dl<0 or dt<=0 or not np.isfinite([t0,dt]).all(): raise ValueError('Invalid header')
    pos=30+dl
    def strings(pos): return [b[pos+i*10:pos+(i+1)*10].decode('ascii').strip() for i in range(nc+1)]
    names=strings(pos);pos+=10*(nc+1);units=strings(pos);pos+=10*(nc+1)
    if len(set(names))!=len(names) or names[0]!='Time' or units[0]!='(s)' or len(b)!=pos+8*nt*nc: raise ValueError('Invalid channel header or payload size')
    a=np.column_stack([t0+dt*np.arange(nt),np.frombuffer(b,dtype='<f8',offset=pos).reshape(nt,nc)])
    if not np.isfinite(a).all(): raise ValueError('Nonfinite output')
    return {n:a[:,i] for i,n in enumerate(names)},dict(zip(names,units))

def value(text,key):
    matches=[line.split()[0] for line in text.splitlines() if len(line.split())>=2 and line.split()[1]==key]
    if len(matches)!=1: raise ValueError(f'Expected unique field {key}')
    return float(matches[0])

def parse_geometry(md,fst,ed):
    sections={}; sec=None
    for line in md.splitlines():
        if line.startswith('---'):
            sec=next((k for k in ('LINE TYPES','POINTS','LINES') if re.search(r'\b'+k+r'\b',line)),None)
            if sec: sections[sec]=[]
        elif sec and line.strip(): sections[sec].append(line.split())
    types={r[0]:dict(d_vol=float(r[1]),m=float(r[2]),EA=float(r[3])) for r in sections['LINE TYPES'][2:]}
    points={int(r[0]):(r[1].lower(),[float(x) for x in r[2:5]]) for r in sections['POINTS'][2:]}
    lines=[]
    for r in sections['LINES'][2:]:
        i,typ,a,b,L,N=int(r[0]),r[1],int(r[2]),int(r[3]),float(r[4]),int(r[5]);
        if points[a][0]!='fixed' or points[b][0]!='vessel': raise ValueError('Expected fixed-to-vessel line')
        lines.append(dict(id=i,type=typ,anchor=points[a][1],fair=points[b][1],length=L,segments=N))
    if [r['id'] for r in lines]!=[1,2,3] or value(ed,'PtfmRefzt')!=0 or value(fst,'MSL2SWL')!=0: raise ValueError('Unsupported geometry/reference origin')
    return dict(types=types,lines=lines,depth=value(fst,'WtrDpth'),rho=value(fst,'WtrDens'),g=value(fst,'Gravity'))

def positions(ch,u,geom,source='ed',order='XYZ'):
    if source=='ed': xyz=['Ptfm'+s for s in ('Surge','Sway','Heave')]; ang=['Ptfm'+s for s in ('Roll','Pitch','Yaw')]; au='(deg)'
    else: xyz=['B1'+s for s in ('Surge','Sway','Heave')];ang=['B1'+s for s in ('Roll','Pitch','Yaw')];au='(rad)'
    if any(u[k]!='(m)' for k in xyz) or any(u[k]!=au for k in ang): raise ValueError('Unexpected pose units')
    tr=np.column_stack([ch[k] for k in xyz]); angles=np.column_stack([ch[k] for k in ang]); R=Rotation.from_euler(order,angles,degrees=au=='(deg)').as_matrix()
    return tr[:,None,:]+np.einsum('tij,kj->tki',R,np.array([l['fair'] for l in geom['lines']]))

def qs(geom,pos):
    import moorpy as mp
    s=mp.System(depth=geom['depth'],rho=geom['rho'],g=geom['g']);
    for k,v in geom['types'].items(): s.setLineType(name=k,lineType=v.copy())
    for i,l in enumerate(geom['lines']):
        s.addPoint(1,np.array(l['anchor']));s.addPoint(-1,pos[0,i]);s.addLine(l['length'],l['type'],nSegs=l['segments'],pointA=2*i+1,pointB=2*i+2)
    s.initialize(); result=[]
    for p in pos:
        row=[]
        for l,sl,x in zip(s.lineList,geom['lines'],p):
            l.setEndPosition(np.array(sl['anchor']),endB=0);l.setEndPosition(x,endB=1);l.staticSolve();row.append(np.linalg.norm(l.fB))
        result.append(row)
    a=np.asarray(result)
    if not np.isfinite(a).all() or (a<0).any(): raise ValueError('Invalid QS forces')
    return a

def stats(t,lo,hi):
    rows=[]
    for cutoff in (0.,20.):
        m=t>=cutoff
        for i in range(4):
            a=lo[m,i] if i<3 else lo[m].max(axis=1); b=hi[m,i] if i<3 else hi[m].max(axis=1)
            rows.append(dict(start_s=cutoff,end_s=float(t[-1]),channel=f'line_{i+1}' if i<3 else 'system_max',qs_peak_N=float(a.max()),dynamic_peak_N=float(b.max()),peak_ratio=float(b.max()/a.max()),rmse_N=float(np.sqrt(np.mean((b-a)**2))),fraction_dyn_gt_qs=float(np.mean(b>a)),max_signed_gap_N=float(np.max(b-a))))
    return rows

def csv_out(p,rows):
    with p.open('w',newline='') as f: w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)

def run(archive,out,geometry_only=False):
    out.mkdir(parents=True,exist_ok=False)
    with zipfile.ZipFile(archive) as z:
        def get(n): return z.read(BASE+n)
        report=json.loads(get('report.json')); raw=get('local.outb'); ref=get('reference.outb')
        if report['status']!='completed' or report['local_sha256']!=digest(raw) or report['reference_sha256']!=digest(ref): raise ValueError('Archive provenance mismatch')
        fst=get('5MW_OC4Semi_WSt_WavesWN.fst'); md=get('NRELOffshrBsline5MW_OC4DeepCwindSemi_MoorDyn.dat');ed=get('NRELOffshrBsline5MW_OC4DeepCwindSemi_ElastoDyn.dat')
    for name,b in [('local.outb',raw),('reference.outb',ref),('5MW_OC4Semi_WSt_WavesWN.fst',fst),('NRELOffshrBsline5MW_OC4DeepCwindSemi_MoorDyn.dat',md),('NRELOffshrBsline5MW_OC4DeepCwindSemi_ElastoDyn.dat',ed)]: (out/name).write_bytes(b)
    geom=parse_geometry(md.decode(),fst.decode(),ed.decode());ch,u=read_outb(raw);refch,ru=read_outb(ref);t=ch['Time'];
    if not np.array_equal(t,refch['Time']) or len(t)!=report['samples']: raise ValueError('Time grid mismatch')
    p=positions(ch,u,geom); alt=positions(ch,u,geom,order='xyz'); hydro=positions(ch,u,geom,source='hydro',order='xyz')
    diag=dict(status='geometry_only',scope='exploratory one-way pose reconstruction; exact MoorDyn fairlead coordinates not archived',archive_sha256=digest(Path(archive).read_bytes()),local_sha256=digest(raw),reference_sha256=digest(ref),script_sha256=digest(Path(__file__).read_bytes()),original_regression_passed=report['n_passed'],original_regression_total=report['n_channels'],samples=len(t),max_rotation_order_difference_m=float(np.max(np.linalg.norm(p-alt,axis=2))),max_ed_vs_hydro_pose_difference_m=float(np.max(np.linalg.norm(p-hydro,axis=2))),geometry=geom)
    (out/'diagnostic.json').write_text(json.dumps(diag,indent=2)+'\n')
    np.savetxt(out/'positions.csv',np.column_stack([t,p.reshape(len(t),9)]),delimiter=',',header='time_s,'+','.join(f'L{i}_{a}_m' for i in range(1,4) for a in 'xyz'),comments='')
    if geometry_only: print(json.dumps(diag,indent=2)); return
    names=[f'FAIRTEN{i}' for i in range(1,4)]
    if any(u[n]!='(N)' for n in names): raise ValueError('Expected FAIRTEN in N')
    hi=np.column_stack([ch[n] for n in names]); start=time.perf_counter();lo=qs(geom,p);elapsed=time.perf_counter()-start;lo_alt=qs(geom,alt);lo_hydro=qs(geom,hydro)
    rows=stats(t,lo,hi);csv_out(out/'metrics.csv',rows)
    np.savetxt(out/'trace.csv',np.column_stack([t,lo,hi,lo_alt,lo_hydro]),delimiter=',',header='time_s,'+','.join(f'L{i}_{k}_N' for k in ('qs','dyn','qs_alt','qs_hydro') for i in range(1,4)),comments='')
    diag.update(status='completed',qs_wall_s=elapsed, max_qs_rotation_order_difference_N=float(np.max(np.abs(lo-lo_alt))),max_qs_ed_vs_hydro_difference_N=float(np.max(np.abs(lo-lo_hydro))),note='QS post-processing uses high-fidelity motion; no prediction or prospective cost benefit claimed. No physical validation. Both windows exploratory.')
    (out/'diagnostic.json').write_text(json.dumps(diag,indent=2)+'\n');print(json.dumps(diag,indent=2));print((out/'metrics.csv').read_text())
    import matplotlib;matplotlib.use('Agg');import matplotlib.pyplot as plt
    fig,ax=plt.subplots(3,1,figsize=(10,8),sharex=True)
    for i,a in enumerate(ax): a.plot(t,lo[:,i]/1e6,label='MoorPy conditional replay');a.plot(t,hi[:,i]/1e6,label='OpenFAST MoorDyn-F',alpha=.8);a.set_ylabel(f'L{i+1} [MN]');a.axvline(20,color='gray',linestyle='--');a.legend()
    ax[-1].set_xlabel('Time [s]');fig.tight_layout();fig.savefig(out/'replay.png',dpi=180);plt.close(fig)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--archive',required=True);p.add_argument('--out',required=True);p.add_argument('--geometry-only',action='store_true');a=p.parse_args();run(a.archive,Path(a.out),a.geometry_only)
