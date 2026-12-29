"""Generate Fig. 5. All 120 held-out observations; fixed policy and no random draws."""
from engineering_rc2 import go,ROOT,arr
from plot_publication import BLUE,RED,TEAL,GRAY,save,sha,panel,OUTFILES,plt,matplotlib,np
import json,platform
def main():
    report,(rows,w,a,L)=go()
    out=ROOT/'docs/figures'
    assert report==json.loads((ROOT/'docs/engineering_rc2.json').read_text()) or json.loads(json.dumps(report))==json.loads((ROOT/'docs/engineering_rc2.json').read_text())
    fig,(ax,bx)=plt.subplots(1,2,figsize=(6.55,3.54))
    fig.subplots_adjust(left=.101,right=.982,bottom=.235,top=.886,wspace=.36)
    x,y=arr(rows,'tp_s'),arr(rows,'hs_m')
    panel(ax,'(a) Fixed decision boundary')
    ax.plot([8,14],[report['boundary'][i] for i in ['8','14']],color=BLUE,linewidth=1.2)
    for mask,c,m,txt in [(~a,GRAY,'x','Deferred'),(a,TEAL,'o','Accepted')]:
        ax.scatter(x[mask],y[mask],color=c,marker=m,s=14,linewidth=.8,label=txt)
    ax.set(xlabel='Peak period (s)',ylabel='Significant wave height (m)',xlim=(7.85,14.15),ylim=(1.4,4.6),xticks=[8,10,12,14],yticks=np.arange(1.5,4.6,.5))
    panel(bx,'(b) Accepted cases only')
    bx.axvline(L,color=BLUE,ls='--',lw=1)
    bx.axhline(L,color=BLUE,ls='--',lw=1)
    bx.plot([1380,1720],[1380,1720],color=GRAY,lw=1,ls=':')
    for mask,c,m,txt in [(a&(w[0]<=L),TEAL,'o',None),(a&(w[0]>L),RED,'^','Accepted, full peak > 1700 kN')]:
        bx.scatter(w[60][mask],w[0][mask],color=c,marker=m,s=23 if c==RED else 14,linewidth=.6,label=txt,zorder=3)
    bx.set(xlabel='Peak over 60–300 s (kN)',ylabel='Peak over 0–300 s (kN)',xlim=(1380,1720),ylim=(1380,1800),xticks=[1400,1500,1600,1700],yticks=[1400,1500,1600,1700,1800])
    fig.legend(loc='lower center',ncol=3,frameon=False,handletextpad=.3,columnspacing=1.1,fontsize=8.5)
    save(fig,out/'figure5_windows',('pdf','svg','png'))
    inputs=['tools/engineering_rc2.py','tools/plot_windows.py','tools/plot_publication.py','tools/audit_v091.py','docs/engineering_rc2.json','docs/audit_v091_raw_local.json','design_v091.json','frozen_policy_v091.json']+[str(p.relative_to(ROOT)) for sub in ['results','pilot_oof'] for p in sorted((ROOT/sub).rglob('*')) if p.suffix in ('.csv','.json')]
    metadata=dict(python=platform.python_version(),matplotlib=matplotlib.__version__,numpy=np.__version__,generator='tools/plot_windows.py',inputs_sha256={i:sha(ROOT/i) for i in inputs},outputs_sha256={p.name:sha(p) for p in OUTFILES})
    (out/'figure5_provenance.json').write_text(json.dumps(metadata,indent=2)+'\n')
if __name__=='__main__':main()
