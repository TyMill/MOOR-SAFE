"""Frozen-policy evaluation. One illustrative threshold; no structural certification."""
import argparse, csv, hashlib, json, math
from pathlib import Path
import numpy as np
from scipy.stats import beta
import surrogate_campaign_v091 as campaign
from replay import read_outb

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def load_json(p):return json.loads(Path(p).read_text())
def load_runs(dirs,partition,policy):
    expected={r['case']:r for r in campaign.design() if r['partition']==partition}; results={}; exe=set();archive=set()
    for folder in map(Path,dirs):
        report=load_json(folder/'report.json')
        if report['status']!='completed' or report['design_sha256']!=policy['design_sha256'] or report['campaign_version']!='0.9.1' or report['script_sha256']!=sha(campaign.__file__):raise ValueError('Report mismatch: '+str(folder))
        exe.add(report['exe_sha256']);archive.add(report['archive_sha256'])
        for r in report['runs']:
            name=r['case']; row=expected[name]
            if name in results or any(r[k]!=v for k,v in row.items()) or r['status']!='completed' or r['returncode']!=0 or not r['ic_convergence_reported']:raise ValueError('Invalid or duplicate case '+name)
            b=folder/name/'local.outb'; raw=b.read_bytes()
            if hashlib.sha256(raw).hexdigest()!=r['output_sha256']:raise ValueError('Hash mismatch '+name)
            c,u=read_outb(raw); target=next(q for q in campaign.summary(c,u,row) if q['start_s']==policy['start_s'])
            y=target[policy['target']]/1000; pred=policy['intercept_kN']+sum(row[k]*v for k,v in zip(policy['features'],policy['coefficients']))
            results[name]=dict(case=name,hs_m=row['hs_m'],tp_s=row['tp_s'],seed=row['seed'],observed_kN=y,predicted_kN=pred,residual_kN=y-pred,output_sha256=r['output_sha256'],wall_s=r['wall_s'])
    if set(results)!=set(expected) or len(exe)!=1 or len(archive)!=1:raise ValueError('Missing cases or incompatible provenance')
    return [results[k] for k in sorted(results)],exe.pop(),archive.pop()

def cp_upper(k,n,confidence):return 1. if n==0 or k==n else float(beta.ppf(confidence,k+1,n-k))
def quantile(residuals,alpha):
    n=len(residuals); k=math.ceil((n+1)*(1-alpha))
    if k>n:raise ValueError('Not enough calibration cases for finite bound')
    return max(0.,float(np.sort(residuals)[k-1])),k

def main():
    p=argparse.ArgumentParser();p.add_argument('--phase',choices=['calibrate','test'],required=True);p.add_argument('--inputs',nargs='+',required=True);p.add_argument('--out',required=True);p.add_argument('--lock');a=p.parse_args()
    policy_path=Path(__file__).with_name('frozen_policy_v091.json');policy=load_json(policy_path)
    if sha(campaign.DESIGN_PATH)!=policy['design_sha256']:raise ValueError('Design changed')
    if a.phase=='test' and not a.lock:raise ValueError('Calibration lock required')
    rows,exe,archive=load_runs(a.inputs,'calibration' if a.phase=='calibrate' else 'test',policy)
    out=Path(a.out);out.mkdir(parents=True,exist_ok=False)
    if a.phase=='calibrate':
        q,k=quantile([r['residual_kN'] for r in rows],policy['alpha_marginal']);result=dict(policy_sha256=sha(policy_path),design_sha256=policy['design_sha256'],exe_sha256=exe,archive_sha256=archive,n=len(rows),rank=k,margin_kN=q,threshold_kN=policy['illustrative_threshold_kN'],method='one-sided split conformal; marginal under exchangeability',calibration_output_hashes=[r['output_sha256'] for r in rows])
        (out/'calibration_lock.json').write_text(json.dumps(result,indent=2)+'\n')
    else:
        lock=load_json(a.lock)
        if any(lock[k]!=v for k,v in dict(policy_sha256=sha(policy_path),design_sha256=policy['design_sha256'],exe_sha256=exe,archive_sha256=archive,n=policy['calibration_n'],threshold_kN=policy['illustrative_threshold_kN']).items()):raise ValueError('Calibration lock mismatch')
        if set(lock['calibration_output_hashes'])&{r['output_sha256'] for r in rows}:raise ValueError('Calibration/test overlap')
        for r in rows:
            r['upper_kN']=r['predicted_kN']+lock['margin_kN'];r['pass']=r['upper_kN']<=lock['threshold_kN'];r['false_accept']=r['pass'] and r['observed_kN']>lock['threshold_kN'];r['bound_miss']=r['observed_kN']>r['upper_kN']
        n=len(rows);accepted=sum(r['pass'] for r in rows);fa=sum(r['false_accept'] for r in rows);u=cp_upper(fa,accepted,policy['confidence']);result=dict(n=n,accepted=accepted,coverage=accepted/n,false_accepts=fa,conditional_risk_estimate=fa/accepted if accepted else None,conditional_risk_upper=u,confidence=policy['confidence'],risk_target=policy['conditional_risk_target'],criterion_met=accepted>0 and u<=policy['conditional_risk_target'],marginal_bound_misses=sum(r['bound_miss'] for r in rows),calibration_lock_sha256=sha(a.lock),scope='synthetic short-window simulator distribution only')
        (out/'test_report.json').write_text(json.dumps(result,indent=2)+'\n')
    with (out/'cases.csv').open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    print(json.dumps(result,indent=2))
if __name__=='__main__':main()
