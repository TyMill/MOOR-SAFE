#!/usr/bin/env python3
"""Generate every publication figure from archived numerical evidence.

No new random draws, solver executions or changes to the frozen model/threshold.
The independent audit and cost diagnostic run before figure generation.
"""
from pathlib import Path
import argparse
import hashlib
import json
import math
import platform
import sys
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
import numpy as np
from audit_v091 import audit, read_csv, read_json
from cost_diagnostic_v091 import calculate

BLUE, TEAL, ORANGE, RED, GRAY, LIGHT = "#203B59", "#007F82", "#B8751C", "#A33132", "#64748B", "#EDF2F5"
plt.rcParams.update({
    "font.family":"DejaVu Sans", "font.size":9, "axes.labelsize":9,
    "axes.titlesize":10, "axes.titleweight":"bold", "axes.spines.top":False,
    "axes.spines.right":False, "axes.edgecolor":BLUE, "axes.labelcolor":BLUE,
    "xtick.color":BLUE, "ytick.color":BLUE, "text.color":BLUE,
    "axes.linewidth":.8, "svg.fonttype":"none", "svg.hashsalt":"moor-safe-v1-publication-rc1",
    "pdf.fonttype":42, "savefig.facecolor":"white", "figure.facecolor":"white"
})
OUTFILES = []

def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def save(fig, target, formats):
    for fmt in formats:
        path=target.with_suffix("."+fmt)
        kwargs={"dpi":600} if fmt=="png" else {}
        if fmt=="svg": kwargs["metadata"]={"Date":None}
        if fmt=="pdf": kwargs["metadata"]={"CreationDate":None,"ModDate":None}
        fig.savefig(path, **kwargs)
        OUTFILES.append(path)
    plt.close(fig)

def panel(ax, title):
    ax.set_title(title, loc="left", pad=8)
    ax.grid(alpha=.18, zorder=0)
    ax.set_axisbelow(True)

def workflow(out, formats, report, threshold):
    fig,ax=plt.subplots(figsize=(6.5,3.8))
    ax.set(xlim=(0,1),ylim=(0,1)); ax.axis("off")
    t=report["test"]; q=report["conformal"]["margin_kN"]
    rows=[
        ("Pilot training", "24 runs | 12 groups, 2 seeds/group", "Fit OLS using Hs and Tp", "Target: fairlead peak, 60–300 s"),
        ("Independent calibration", "60 synthetic simulation cases", "Freeze one-sided gate", f"Margin {q:.2f} kN; accept U ≤ {threshold:.0f} kN"),
        ("Held-out evaluation", "120 separate simulation cases", "Evaluate frozen decisions", f"{t['accepted']}/120 accepted; {t['false_accepts']}/{t['accepted']} false accepts")]
    for j,(a,b,c,d) in enumerate(rows):
        y=.68-j*.29
        for x,w,head,detail,col,face in [
                (.015,.455,a,b,BLUE,LIGHT),(.525,.46,c,d,TEAL,"#E4F3F0")]:
            ax.add_patch(FancyBboxPatch((x,y),w,.22,boxstyle="round,pad=.006,rounding_size=.017",linewidth=1,edgecolor=col,facecolor=face))
            ax.text(x+.016,y+.163,head,weight="bold",fontsize=10,color=col,va="center")
            ax.text(x+.016,y+.074,detail,fontsize=8.5,va="center")
        ax.add_patch(FancyArrowPatch((.475,y+.11),(.52,y+.11),arrowstyle="-|>",mutation_scale=12,color=GRAY,lw=1.1))
        if j<2:
            ax.add_patch(FancyArrowPatch((.755,y-.005),(.755,y-.065),arrowstyle="-|>",mutation_scale=11,color=TEAL,lw=1.1))
    ax.text(.015,.96,"Distinct simulation partitions",fontsize=10,weight="bold")
    ax.text(.525,.96,"Frozen model and decision",fontsize=10,weight="bold")
    ax.text(.015,.025,"Illustrative synthetic-domain screening; not structural certification.",color=GRAY,fontsize=8.5)
    fig.subplots_adjust(left=.025,right=.975,bottom=.02,top=.98)
    save(fig,out/"figure1_protocol",formats)

def decisions(out, formats, rows, threshold):
    y=np.array([float(r["observed_kN"]) for r in rows])
    point=np.array([float(r["predicted_kN"]) for r in rows]); upper=np.array([float(r["upper_kN"]) for r in rows])
    lo=math.floor(min(y.min(),point.min(),upper.min())/100)*100
    hi=math.ceil(max(y.max(),point.max(),upper.max())/100)*100
    fig,axes=plt.subplots(1,2,figsize=(6.5,3.8),sharex=True,sharey=True)
    for ax,score,title,xl in zip(axes,(point,upper),("(a) Ungated OLS (post hoc)","(b) Frozen MOOR-SAFE"),("OLS prediction (kN)","Calibrated upper bound (kN)")):
        accept=score<=threshold; false=accept&(y>threshold)
        ax.axvspan(lo,threshold,facecolor="#E4F3F0",zorder=0)
        ax.plot([lo,hi],[lo,hi],ls=":",color=GRAY,lw=.8,zorder=1)
        ax.axvline(threshold,ls="--",color=BLUE,lw=1)
        ax.axhline(threshold,ls="--",color=BLUE,lw=1)
        ax.scatter(score[~accept],y[~accept],s=20,facecolors="white",edgecolors=ORANGE,linewidths=.8,zorder=2)
        ax.scatter(score[accept&~false],y[accept&~false],s=20,c=TEAL,alpha=.85,linewidths=.3,edgecolors="white",zorder=3)
        if false.any(): ax.scatter(score[false],y[false],s=66,c=RED,marker="x",linewidths=1.8,zorder=4)
        ax.set(xlim=(lo,hi),ylim=(lo,hi),xlabel=xl,aspect="equal")
        ticks=np.arange(math.ceil(lo/200)*200,hi+1,200)
        ax.set_xticks(ticks); ax.set_yticks(ticks)
        ax.set(xlim=(lo,hi),ylim=(lo,hi))
        panel(ax,title)
        ax.text(.035,.96,f"{accept.sum()}/{len(y)} accepted\n{false.sum()} false accept" + ("s" if false.sum()!=1 else ""),
                transform=ax.transAxes,ha="left",va="top",fontsize=8.5,
                bbox=dict(facecolor="white",edgecolor="#BBC4CB",boxstyle="round,pad=.3"))
    axes[0].set_ylabel("Observed simulator fairlead peak (kN)")
    legend=[Line2D([0],[0],marker="o",color="none",markerfacecolor=TEAL,markeredgecolor=TEAL,label="Accepted",markersize=5),
            Line2D([0],[0],marker="o",color="none",markerfacecolor="white",markeredgecolor=ORANGE,label="Deferred",markersize=5),
            Line2D([0],[0],marker="x",color=RED,linestyle="None",label="False accept",markersize=6),
            Line2D([0],[0],color=BLUE,ls="--",label=f"{threshold:.0f} kN threshold")]
    fig.legend(handles=legend,loc="lower center",bbox_to_anchor=(.50,.01),ncol=4,frameon=False,fontsize=8)
    fig.subplots_adjust(left=.125,right=.95,top=.88,bottom=.20,wspace=.18)
    save(fig,out/"figure2_test_decisions",formats)

def tradeoff(out,formats,report):
    fig,(a,b)=plt.subplots(2,1,figsize=(6.5,4.35))
    labels=["Frozen MOOR-SAFE","Ungated OLS (post hoc)"]
    for i,(r,c) in enumerate(zip((report["test"],report["diagnostic_ungated_ols"]),(TEAL,GRAY))):
        n=r["accepted"]; f=r["false_accepts"]; point=100*f/n; lim=100*r["conditional_risk_upper_95"]
        a.plot([point,lim],[i,i],color=c,lw=2.1)
        a.plot(point,i,marker="o",color=c,ms=5);a.plot(lim,i,marker="|",color=c,ms=12,mew=1.5)
        a.text(lim-.10 if lim<5 else lim+.11,i-.22 if lim<5 else i,f"{lim:.2f}%",ha="right" if lim<5 else "left",va="center",color=c,weight="bold")
        a.text(.11,i+.23,f"{f}/{n} false accepts",va="center",color=c,fontsize=8)
        b.barh(i,100*r["coverage"],color=c,height=.44)
        b.text(100*r["coverage"]+1.5,i,f"{100*r['coverage']:.2f}%  ({n}/120)",va="center",color=c,fontsize=9)
    a.axvline(5,color=RED,lw=1.05,ls="--")
    a.set(xlim=(-.13,7.15),ylim=(1.49,-.41),xlabel="Conditional false-acceptance risk (%)",yticks=[0,1],yticklabels=labels)
    a.set_xticks(range(8))
    b.set(xlim=(0,100),ylim=(1.42,-.42),xlabel="Accepted test cases (%)",yticks=[0,1],yticklabels=labels)
    panel(a,"(a) Risk estimate and exact one-sided 95% upper limit")
    panel(b,"(b) Decision coverage")
    for ax in (a,b):
        ax.spines["left"].set_visible(False); ax.tick_params(axis="y",length=0)
    a.text(5.04,-.29,"5% target",color=RED,fontsize=8,va="center")
    fig.subplots_adjust(left=.29,right=.98,top=.92,bottom=.12,hspace=.87)
    save(fig,out/"figure3_risk_coverage",formats)

def costs(out,formats,c):
    a,d=c["accepted_solver_hours"],c["deferred_solver_hours"]
    setup=c["pilot_plus_calibration_solver_hours"]; full=c["pilot_calibration_plus_validation_solver_hours"]
    s=c["illustrative_avoided_solver_hours_per_future_case"]
    fig,(ax,bx)=plt.subplots(2,1,figsize=(6.5,4.3),gridspec_kw={"height_ratios":[.8,1.8]})
    ax.barh([0],[a],color=TEAL,height=.43)
    ax.barh([0],[d],left=[a],color="#DBB27A",height=.43)
    ax.text(a/2,0,f"Accepted: {a:.2f} h\n67 cases",ha="center",va="center",color="white",weight="bold")
    ax.text(a+d/2,0,f"Deferred: {d:.2f} h\n53 cases",ha="center",va="center",color=BLUE,weight="bold")
    ax.set(xlim=(0,10),ylim=(-.38,.38),yticks=[],xlabel="Recorded solver wall-time sum (h)")
    ax.spines["left"].set_visible(False);panel(ax,"(a) Actual test solver time — all 120 labels simulated")
    x=np.arange(0,451)
    for invest,col,label,n in [(setup,TEAL,"Pilot + calibration",c["illustrative_break_even_future_cases_fit_and_calibration_only"]),(full,BLUE,"Including independent validation",c["illustrative_break_even_future_cases_including_validation"])]:
        bx.plot(x,x*s-invest,color=col,lw=1.8,label=label)
        bx.scatter(n,n*s-invest,s=32,color=col,zorder=3)
        bx.annotate(f"{n} cases",(n,n*s-invest),xytext=(0,13 if n<200 else -19),textcoords="offset points",ha="center",fontsize=8.5,color=col)
    bx.axhline(0,color=GRAY,ls="--",lw=1)
    bx.set(xlim=(0,450),xlabel="Future cases (illustrative)",ylabel="Net avoided solver-hours")
    bx.legend(loc="upper left",frameon=False,fontsize=8)
    panel(bx,"(b) Counterfactual break-even at zero screening overhead")
    fig.subplots_adjust(left=.115,right=.98,top=.91,bottom=.12,hspace=.76)
    save(fig,out/"figure4_solver_cost",formats)

def design(out,formats,root):
    fig,axes=plt.subplots(1,3,figsize=(6.5,2.85),sharex=True,sharey=True)
    pilot=read_csv(root/"results/surrogate_smoke_v081/design.csv")+read_csv(root/"results/surrogate_remaining_v081/design.csv")
    cases=read_json(root/"design_v091.json")
    for ax,rows,c,title in [(axes[0],pilot,BLUE,"(a) Pilot: 24"),(axes[1],[r for r in cases if r["partition"]=="calibration"],TEAL,"(b) Calibration: 60"),(axes[2],[r for r in cases if r["partition"]=="test"],ORANGE,"(c) Test: 120")]:
        x=[float(r["tp_s"]) for r in rows];y=[float(r["hs_m"]) for r in rows]
        ax.scatter(x,y,s=24 if ax is axes[0] else 11,c=c,alpha=.78,edgecolors="white",linewidths=.25)
        ax.set(xlim=(7.75,14.25),ylim=(1.3,4.7),xticks=[8,10,12,14],yticks=[1.5,2.5,3.5,4.5],xlabel="Peak period (s)")
        panel(ax,title)
    axes[0].set_ylabel("Significant wave height (m)")
    
    fig.subplots_adjust(left=.11,right=.98,top=.85,bottom=.22,wspace=.12)
    save(fig,out/"figureS1_design",formats)

def calibration(out,formats,root,report):
    rows=read_csv(root/"results/cal_lock_v091/cases.csv")
    ordered=np.sort([float(r["residual_kN"]) for r in rows]); ranks=np.arange(1,len(rows)+1)
    q=report["conformal"]["margin_kN"]; k=report["conformal"]["rank"]
    fig,ax=plt.subplots(figsize=(6.5,3.15))
    ax.plot(ranks,ordered,lw=1.5,c=BLUE,zorder=2)
    ax.scatter(ranks,ordered,s=13,color=BLUE,zorder=3)
    ax.axhline(q,c=TEAL,lw=1.1,ls="--");ax.axvline(k,c=TEAL,lw=1,ls="--")
    ax.scatter(k,ordered[k-1],s=56,color=TEAL,edgecolor="white",lw=.6,zorder=4)
    ax.annotate(f"Rank {k} of {len(rows)}\nMargin {q:.2f} kN",(k,ordered[k-1]),xytext=(-115,-68),
                textcoords="offset points",arrowprops=dict(arrowstyle="->",color=TEAL),fontsize=9,color=TEAL,
                bbox=dict(boxstyle="round,pad=.3",fc="white",ec=TEAL))
    ax.axhline(0,c=GRAY,ls=":",lw=.8)
    ax.set(xlim=(0,62),xlabel="Ascending calibration residual rank",ylabel="Observed − OLS prediction (kN)")
    panel(ax,"One-sided split-conformal calibration (n = 60)")
    fig.subplots_adjust(left=.135,right=.98,top=.86,bottom=.20)
    save(fig,out/"figureS2_calibration",formats)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    parser.add_argument("--out",type=Path)
    parser.add_argument("--formats",nargs="+",choices=["svg","pdf","png"],default=["svg","pdf","png"])
    args=parser.parse_args(); root=args.root.resolve(); out=(args.out or root/"docs/figures").resolve()
    out.mkdir(parents=True,exist_ok=True)
    report=audit(root)
    c=calculate(root)
    threshold=read_json(root/"frozen_policy_v091.json")["illustrative_threshold_kN"]
    rows=read_csv(root/"results/test_eval_v091/cases.csv")
    workflow(out,args.formats,report,threshold); decisions(out,args.formats,rows,threshold)
    tradeoff(out,args.formats,report); costs(out,args.formats,c); design(out,args.formats,root)
    calibration(out,args.formats,root,report)
    sources=["tools/plot_publication.py","tools/audit_v091.py","tools/cost_diagnostic_v091.py",
             "docs/audit_v091_tabular.json","frozen_policy_v091.json","design_v091.json",
             "results/test_eval_v091/cases.csv","results/test_v091/report.json","results/cal_lock_v091/cases.csv",
             "results/surrogate_smoke_v081/design.csv","results/surrogate_remaining_v081/design.csv"]
    manifest={"generator":"tools/plot_publication.py","randomness":"none; exact archived input cases; no PRNG used in figure rendering",
              "python":platform.python_version(),"numpy":np.__version__,"matplotlib":matplotlib.__version__,
              "platform":platform.platform(),"inputs_sha256":{s:sha(root/s) for s in sources},
              "outputs_sha256":{p.name:sha(p) for p in sorted(OUTFILES)}}
    (out/"figure_provenance.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
    print(f"Generated {len(OUTFILES)} files for six figures; wrote figure_provenance.json.")
if __name__=="__main__": main()
