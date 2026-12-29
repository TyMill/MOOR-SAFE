"""Descriptive reanalysis of archived simulation cases. No new solver calls or PRNG draws."""
from pathlib import Path
import csv, json, math, sys, hashlib
import numpy as np
from scipy.stats import beta, binomtest, binom
from audit_v091 import audit, read_csv, read_json, cp_upper, TRAIN, CAL, TEST
ROOT=Path(__file__).resolve().parents[1]
def arr(rows,key):return np.array([float(r[key]) for r in rows])
def stats(v):return [float(t) for t in (min(v),np.median(v),np.quantile(v,.95),max(v))]
def go(root=ROOT):
    a=audit(root)
    raw=read_json(root/'docs/audit_v091_raw_local.json')
    assert all(raw[k]==v for k,v in a.items() if k not in ('audit_level','raw_binary_cases_verified','unverified'))
    assert raw['raw_binary_cases_verified']==204 and raw['status']=='PASS'
    P=read_json(root/'frozen_policy_v091.json')
    L=P['illustrative_threshold_kN']
    q=a['conformal']['margin_kN']
    b=P['intercept_kN'];bh,bt=P['coefficients']
    table={}; runs={}
    for folder in TRAIN+CAL+TEST:
        where=root/'results'/folder
        runs.update({r['case']:r for r in read_json(where/'report.json')['runs']})
        for row in read_csv(where/'targets.csv'):table[(row['case'],int(row['start_s']))]=row
    assert len(table)==612 and len(runs)==204
    x=read_csv(root/"results/test_eval_v091/cases.csv")
    ids=[r['case'] for r in x]
    windows={w:arr([table[i,w] for i in ids],'fairlead_system_peak_N')/1000 for w in [0,60,120]}
    y=arr(x,'observed_kN'); u=arr(x,'upper_kN'); mu=arr(x,'predicted_kN'); hs=arr(x,'hs_m'); tp=arr(x,'tp_s')
    assert np.allclose(y,windows[60],atol=1.e-8,rtol=0)
    assert np.all(windows[0]>=y) and np.all(windows[120]<=y)
    A=u<=L;D=~A;M=y>u;E=y>L
    r={'post_hoc':True,'ordered_summary':'min, median, 95th sample percentile (linear interpolation), max'}
    r['window_summary']={w:dict(pks=stats(v),n_exceed=int(sum(v>L)),accepted_exceed=int(sum(A & (v>L))),changes=int(sum(v!=y)),mean_delta=float((v-y).mean()),max_abs_delta=float(abs(v-y).max())) for w,v in windows.items()}
    r['crossing_cases']=[(i,float(yy),float(zz)) for i,yy,zz,ac in zip(ids,windows[0],y,A) if ac and yy>L]
    r['lines']={}
    for label in ('fairlead','anchor'):
        vals=np.array([[float(table[i,60][f'{label}_{k}_peak_N'])/1000 for k in (1,2,3)] for i in ids])
        r['lines'][label]=[stats(v) for v in vals.T]
        r['lines'][label+'_unique_second_all_cases_and_windows']=int(sum(float(t[label+'_2_peak_N'])>max(float(t[label+'_1_peak_N']),float(t[label+'_3_peak_N'])) for t in table.values()))
        r['lines'][label+'_second_test']=int(sum(vals[:,1]>np.maximum(vals[:,0],vals[:,2])))
        if label=='anchor':r['lines']['fairlead_minus_anchor']=stats(y-vals.max(axis=1))
    r['response']={}
    for col in ('surge_max_abs_m','pitch_max_abs_deg'):
        v=arr([table[i,60] for i in ids],col)
        r['response'][col]=dict(accepted=stats(v[A]),deferred=stats(v[D]),correlation=float(np.corrcoef(y,v)[0,1]))
    def h(t,margin=q):return (L-b-margin-bt*t)/bh
    r['boundary']={str(t):h(t) for t in [8,11,14]}
    r['uniform_idealized_accept_prob']=(h(11)-1.5)/3
    r['ungated_idealized_accept_prob']=(h(11,0)-1.5)/3
    r['area_reduction_m']=q/bh
    r['observed_coverage_exact95']=list(binomtest(int(sum(A)),len(y)).proportion_ci())
    r['risk_one_error_67']=cp_upper(1,int(sum(A)))
    r['min_accepted_by_false_count']=[next(n for n in range(k+1,201) if binom.cdf(k,n,.05)<=.05) for k in (0,1,2)]
    r['probability_sufficient_acceptances_if_zero_risk']=float(binom.sf(r['min_accepted_by_false_count'][0]-1,len(x),r['uniform_idealized_accept_prob']))
    r['miss_cases']=[{k:t[k] for k in ['case','hs_m','tp_s','predicted_kN','upper_kN','observed_kN','pass']} for t,m in zip(x,M) if m]
    r['test']={'rmse':float(np.sqrt(np.mean((mu-y)**2))),'mae':float(abs(mu-y).mean()),'bias_predicted_minus_observed':float((mu-y).mean()),'max_under':float(max(y-mu)),'max_under_id':ids[int(np.argmax(y-mu))],
        'max_y_accepted':float(max(y[A])),'max_U_accepted':float(max(u[A])),'min_U_deferred':float(min(u[D])),'n_miss_accepted':int(sum(M&A)),'n_miss_deferred':int(sum(M&D)),'n_exceed_no_miss':int(sum(E&~M)),
        'max_Hs_accepted':float(max(hs[A])),'min_Hs_deferred':float(min(hs[D])),'point_only_error_ids':[i for i,f in zip(ids,(mu<=L)&E) if f]}
    r['pilot']={}
    prior=read_csv(root/'pilot_oof/audit.csv')
    tr=[row['case'] for row in prior]
    assert len(set(tr))==len(tr)==24 and all(runs[v['case']]['output_sha256']==v['output_sha256'] for v in prior)
    pairs=[]
    for group in sorted(set(runs[i]['group'] for i in tr)):
        vals=[float(table[i,60]['fairlead_system_peak_N'])/1000 for i in tr if runs[i]['group']==group]
        assert len(vals)==2
        pairs.append(abs(vals[0]-vals[1]))
    r['pilot']['pair_gap_mean_max_sd']=[float(np.mean(pairs)),max(pairs),float(np.sqrt(np.mean(np.square(pairs))/2))]
    oof=read_csv(root/'pilot_oof/predictions.csv')
    for row in read_csv(root/'pilot_oof/metrics.csv'):
        if row['target']!='fairlead_system_peak_N' or int(row['start_s'])!=60:continue
        model=row['model']
        v=[t for t in oof if t['start_s']=='60' and t['model']==model and t['target']==row['target']]
        assert len(v)==24 and set(t['case'] for t in v)==set(tr)
        assert all(abs(float(z['observed'])-float(table[z['case'],60]['fairlead_system_peak_N'])/1000)<1e-8 and z['group']==table[z['case'],60]['group'] for z in v)
        err=arr(v,'observed')-arr(v,'predicted')
        vals=[float(np.mean(abs(err))),float(np.sqrt(np.mean(err**2))),float(max(err))]
        assert np.allclose(vals,[float(row[k]) for k in ('mae','rmse','max_underprediction')],atol=1.e-7,rtol=0)
        r['pilot'][model]=vals
    assert len(r['pilot'])==8
    for s in ('case','seed','tp_s','hs_m'):
        assert all(str(t[s])==str(table[t['case'],60][s]) for t in x)
    r['verification']={'CIs_cross_checked':all(abs(cp_upper(k,n)-beta.ppf(.95,k+1,n-k))<1e-12 for k,n in [(0,67),(1,89),(1,67)]),'target_rows':len(table)}
    assert r['verification']['CIs_cross_checked']
    return r,(x,windows,A,L)
if __name__=='__main__':print(json.dumps(go()[0],indent=2,allow_nan=False))
