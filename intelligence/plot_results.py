"""Render the fixed retrospective study's audit figures to one PNG."""
import argparse
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def plot(data,path):
    fig, axs=plt.subplots(2,2,figsize=(12,8),layout="constrained")
    fig.suptitle("XRP 15-minute contracts | Retrospective evaluation",fontsize=17,fontweight="bold")
    market="market_midpoint"
    model="combined_ridge_platt"
    names={market:"Kalshi midpoint",model:"Calibrated challenger","threshold_ridge":"Threshold proxy"}
    colors=("#009bc7","#7752bb","#566574")
    ax=axs[0,0]
    ax.plot([0,1],[0,1],"--",color="#aab1bb",zorder=0)
    for (name,label),color in zip(names.items(),colors):
        points=data["predictions"][name]["reliability"]
        ax.plot([r[2] for r in points],[r[3] for r in points],marker="o",label=label,color=color)
    ax.set(title="Reliability",xlabel="Mean predicted YES",ylabel="Observed YES frequency",xlim=(0,1),ylim=(0,1))
    ax.legend(loc="upper left",frameon=False,fontsize=8)
    ax=axs[0,1]
    horizons=["0–60","61–180","181–360","361–600","601–900"]
    for (name,label),color in zip(names.items(),colors):
        ax.plot(horizons,[data["groups"][name][f"remaining:{i}"]["brier"] for i in range(5)],
                color=color,marker="o",label=label)
    ax.set(title="Forecast error by time remaining",xlabel="Seconds remaining",ylabel="Brier score (lower is better)")
    ax=axs[1,0]
    policies=[item for name,item in data["strategies"].items() if name.startswith("participation_")]
    unique={item["policy"]["edge"]:item for item in policies}
    for case,color in (("primary",colors[0]),("stress",colors[1])):
        values=sorted((x[case]["participation"]*100,x[case]["net"]/100) for x in unique.values())
        ax.plot([x for x,y in values],[y for x,y in values],color=color,marker="o",label=case.title())
    ax.axhline(0,color="#aab1bb",linestyle="--")
    ax.set(title="Participation versus net after fees",xlabel="Eligible markets traded (%)",ylabel="Net P&L ($)")
    ax.legend(frameon=False)
    ax=axs[1,1]
    exits=("legacy_exit_proxy","fixed_net_target","settle","settlement_value","buffered_value","fitted_stopping")
    labels=["Legacy exit","Fixed target","Hold to settle","Settle value","Buffered value","Fitted stopping"]
    values=[data["strategies"][name]["primary"] for name in exits]
    ax.barh(labels,[r["net"]/100 for r in values],color=colors[0],label="Net P&L")
    ax.scatter([r["observed_liquidation_drawdown"]/100 for r in values],range(len(values)),color=colors[1],
               zorder=3,label="Liquidation-mark drawdown")
    ax.invert_yaxis()
    ax.axvline(0,color="#aab1bb",linestyle="--")
    ax.set(title="Matched exit policies",xlabel="Dollars")
    ax.legend(frameon=False,fontsize=8)
    for ax in axs.flat:
        ax.spines[["right","top"]].set_visible(False)
        ax.grid(alpha=.16)
    fig.savefig(path,dpi=160,metadata={"Title":"XRP offline forecasting and execution sensitivity"})


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("results")
    p.add_argument("png")
    args=p.parse_args()
    with open(args.results,encoding="utf-8") as file:
        plot(json.load(file),args.png)
