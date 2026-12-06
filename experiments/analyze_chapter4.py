"""Produce chapter 4 tables and figures from recorded scheduler output."""
import csv
from collections import defaultdict
from datetime import datetime
from statistics import median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties, fontManager

from run_chapter4 import ROOT, BRANCH, END
from run_scheduled_pressure_96 import EVENT_START, ROOT as PROJECT

FORMAL, PAIRED = ROOT/"formal96", ROOT/"paired64"
FIGURES = ROOT/"figures"
FIGURES.mkdir(parents=True, exist_ok=True)


def read(folder, name):
    with (folder/(name+".csv")).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def save(folder, name, rows):
    with (folder/(name+".csv")).open("w", newline="", encoding="utf-8") as f:
        w=csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def group_trials(folder):
    groups=defaultdict(list)
    for row in read(folder, "minutes"):
        groups[row["case_id"]].append(row)
    return groups


def relative(row, field="inference"):
    return int(row[field])-EVENT_START


def same_warning(row):
    return bool(row["trend_proposed"]) and row["proposed_direction"]==row["expected"]


formal=group_trials(FORMAL)
paired=group_trials(PAIRED)
assert len(formal)==96 and len(paired)==64
settings={x["case_id"]:x for x in read(FORMAL,"configuration")}
drift_results=[]

for case, rows in formal.items():
    item=settings[case]
    end = {"cyclic":90,"step":90,"gradual":95}[item["profile"]]
    assert [relative(r,"minute") for r in rows]==list(range(end+1))
    for direction, field, sign in (("up","signed_up",1),("down","signed_down",-1)):
        valid=[(relative(r),float(r[field])*sign) for r in rows if r[field]!=""]
        first_level=[minute for minute,value in valid if value>=2.0]
        second_level=[minute for minute,value in valid if value>=2.5]
        drift_results.append(dict(case_id=case,tag=item["tag"],profile=item["profile"],
            input_direction=item["direction"],ratio_direction=direction,
            scope_rounds=len(rows),valid=len(valid),invalid=len(rows)-len(valid),
            signed_median=(sign*median(v for _,v in valid) if valid else None),
            peak_abs=max((v for _,v in valid),default=None),
            first_l1=first_level[0] if first_level else None,l1_rounds=len(first_level),
            first_l2=second_level[0] if second_level else None,l2_rounds=len(second_level)))
save(FORMAL,"drift_by_trial_direction",drift_results)

events=defaultdict(list)
for event in read(PAIRED,"alarm_history"):
    if event["alarm_type"]=="FORECAST":
        events[event["case_id"]].append(event)
def minute_of(timestamp):
    return int(datetime.fromisoformat(timestamp).timestamp()//60)-EVENT_START if timestamp else None

paired_results=[]
round_errors=[]
for item in read(PAIRED,"configuration"):
    case=item["case_id"]
    rows=[r for r in paired[case] if 0<=relative(r,"minute")<=END]
    crossing=int(item["crossing_minute"]) if item["crossing_minute"] else None
    returning=item["behavior"]=="return"
    warnings=[row for row in rows if same_warning(row)
              and (crossing is None or relative(row)<crossing)]
    pre=[row for row in warnings if relative(row)<=BRANCH]
    post=[row for row in warnings if relative(row)>BRANCH]
    first=warnings[0] if warnings else None
    before=next(r for r in rows if relative(r)==BRANCH)
    lost=next((relative(r) for r in rows if relative(r)>BRANCH and not same_warning(r)),None)
    activated=before["trend_alarm_id"]
    event=next((e for e in events[case] if e["alarm_id"]==activated),None)
    cleared=minute_of(event["cleared_at"]) if event else None
    later_reissued=bool(lost is not None and any(relative(x)>lost for x in post))
    lead=crossing-relative(first) if crossing is not None and first else None
    estimate=float(first["trend_proposed"]) if first else None
    error=estimate-lead if lead is not None else None
    paired_results.append(dict(case_id=case,tag=item["tag"],direction=item["direction"],
          behavior=item["behavior"],crossing=crossing,pre_warning_rounds=len(pre),post_warning_rounds=len(post),
          first_warning=relative(first) if first else None,same_direction_rounds=len(warnings),
          existing_alarm_at_branch=activated,first_no_same_output=lost if returning else None,
          clear_of_branch_alarm=cleared if returning else None,
          reissued_same_direction=int(later_reissued) if returning else None,
          first_lead=lead,first_estimate=estimate,first_signed_error=error))
    if crossing is not None:
        for row in warnings:
            remain=crossing-relative(row)
            predict=float(row["trend_proposed"])
            round_errors.append(dict(case_id=case,time=relative(row),matched_remaining=remain,
                forecast=predict,signed_error=predict-remain,after_branch=int(relative(row)>BRANCH)))
save(PAIRED,"paired_outcomes",paired_results)
save(PAIRED,"forecast_errors",round_errors)

fontpath=PROJECT/"kaiu.ttf"
font=FontProperties(fname=str(fontpath))
path=PROJECT.parent/"Scheduled96_Thesis/fonts/texgyretermes-regular.otf"
if not path.exists():
    path=PROJECT/"fonts/texgyretermes-regular.otf"
if path.exists():
    fontManager.addfont(str(path))
    plt.rcParams["font.family"]=FontProperties(fname=str(path)).get_name()
plt.rcParams.update({"axes.unicode_minus":False,"pdf.fonttype":42,"font.size":12})
blue,dark,grid="#17496b","#273844","#dce4eb"
example=sorted({r["tag"] for r in drift_results})[0]


def setup_axis(axis, ylabel):
    axis.spines[["top","right"]].set_visible(False)
    axis.grid(axis="y", color=grid, linewidth=.65)
    axis.set_axisbelow(True)
    axis.set_ylabel(ylabel,fontproperties=font,color=dark)


def values(rows, column):
    return [float(r[column]) if r[column] else float("nan") for r in rows]


for name, title in (("cyclic","週期負載"),("step","階梯偏移"),("gradual","漸進偏移")):
    fig, ax=plt.subplots(2, 2, figsize=(8,4.35), sharex="col",layout="constrained")
    for i,d in enumerate(("up","down")):
        group=formal[f"{example}-{name}-{d}"]
        pressure, ratio=ax[:,i]
        pressure.set_title(title+("（a）" if i==0 else "（b）"),fontproperties=font,fontsize=14)
        pressure.plot([relative(r,"minute") for r in group],values(group,"pressure"),color=blue,lw=1.5,
                      drawstyle="steps-post" if name=="step" else "default")
        for setting in ("hi","lo"):
            pressure.axhline(float(group[0][setting]),color=".4",ls=":",lw=.9)
        ratio.plot([relative(r) for r in group],values(group,"signed_up"),color=blue,label=r"$N_+$")
        ratio.plot([relative(r) for r in group],values(group,"signed_down"),color=blue,ls="--",label=r"$N_-$")
        for threshold in (-2.5,-2,2,2.5):
            ratio.axhline(threshold,color=".5",ls=":" if abs(threshold)==2.5 else "--",lw=.65)
        ratio.legend(frameon=False,loc="best")
        if group[0]["crossing"]:
            for aa in (pressure,ratio):
                aa.axvline(int(group[0]["crossing"])-EVENT_START,color=".5",ls=":",lw=.9)
        setup_axis(pressure,"壓力 (bar)")
        setup_axis(ratio,"偏移比例")
        ratio.set_xlabel("試驗開始後時間 (min)",fontproperties=font)
    fig.savefig(FIGURES/(name+".pdf"))
    plt.close(fig)

fig, ax=plt.subplots(3,2,figsize=(8.1,6.15),sharex="col",layout="constrained")
for j,d in enumerate(("up","down")):
    pressure,forecast,alarm=ax[:,j]
    for key,label,style in (("return","暫時接近","--"),("continue","持續逼近","-")):
        group=[r for r in paired[f"{example}-{d}-{key}"] if 0<=relative(r,"minute")<=END]
        pressure.plot([relative(r,"minute") for r in group],values(group,"pressure"),ls=style,color=blue,label=label)
        forecast.plot([relative(r) for r in group],[float(r["trend_proposed"]) if same_warning(r) else float("nan") for r in group],
                      color=blue,ls=style,lw=1.5)
        alarm.step([relative(r) for r in group],[int(bool(r["trend_alarm_id"]))
                   for r in group],where="post",color=blue,ls=style)
        if key=="continue":
            pressure.axhline(float(group[0]["hi" if d=="up" else "lo"]),color=".45",ls=":",lw=1)
    pressure.set_title("朝 HI" if d=="up" else "朝 LO",fontproperties=font,fontsize=14)
    pressure.legend(frameon=False,prop=font)
    for aa,label in ((pressure,"壓力 (bar)"),(forecast,"預估剩餘時間 (min)"),(alarm,"預警狀態")):
        setup_axis(aa,label)
        aa.axvline(BRANCH,color=".45",ls=":",lw=.8)
    alarm.set_yticks([0,1])
    alarm.set_yticklabels(["無","有"],fontproperties=font)
    alarm.set_xlabel("試驗開始後時間 (min)",fontproperties=font)
fig.savefig(FIGURES/"paired-forecast.pdf")
plt.close(fig)
