"""Charts for the Word report. Run: .venv/bin/python src/report_charts.py  -> report/fig_*.png"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
import common as C  # noqa: E402

ROOT = C.ROOT
OUT = ROOT / "report"
OUT.mkdir(exist_ok=True)
BLUE, ORANGE, GREY, INK, MUTE = "#257de0", "#f47230", "#bdbdbd", "#191919", "#666666"
plt.rcParams.update({"font.size": 9, "axes.edgecolor": MUTE, "axes.labelcolor": INK, "xtick.color": MUTE,
                     "ytick.color": MUTE, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.color": "#e6e6e6", "grid.linewidth": 0.6, "figure.dpi": 200})


def equity():
    d = pd.read_csv(ROOT / "strategies/month_end_fix/daily_pnl.csv", parse_dates=["date"]).set_index("date")
    fig, ax = plt.subplots(figsize=(6.4, 2.6))
    ax.plot(d.index, d.pnl_bp_median_cost.cumsum(), color=BLUE, lw=1.8, label="Firm cost (median spread x2)")
    ax.plot(d.index, d.pnl_bp_stress_cost.cumsum(), color=ORANGE, lw=1.8, label="Stress cost (p90 + 0.25 bp slip)")
    ax.set_ylabel("Cumulative net P&L, bp\n(1x gross exposure)")
    ax.legend(frameon=False, loc="upper left")
    fig.tight_layout(); fig.savefig(OUT / "fig_equity.png"); plt.close(fig)


def mechanism():
    ev = pd.read_csv(ROOT / "results/events.csv", parse_dates=["date"])
    b = ev.groupby("date").agg(x=("x", "first"), y=("y", "mean"))
    beta = (ev.x * ev.y).sum() / (ev.x ** 2).sum()
    fig, ax = plt.subplots(figsize=(6.4, 3.0))
    ax.axhline(0, color=INK, lw=0.6); ax.axvline(0, color=INK, lw=0.6)
    ax.scatter(b.x, b.y, s=22, color=BLUE, edgecolor="white", linewidth=0.8, zorder=3)
    xs = np.linspace(b.x.min(), b.x.max(), 10)
    ax.plot(xs, beta * xs, color=ORANGE, lw=1.6, label=f"fit: {beta*100:.2f} bp per 100 bp of US500 MTD")
    ax.set_xlabel("US500 month-to-date return at 15:55 London, bp (known before the trade)")
    ax.set_ylabel("USD move 16:03->16:30, bp\n(avg of 5 pairs)")
    ax.legend(frameon=False, loc="upper left")
    fig.tight_layout(); fig.savefig(OUT / "fig_mechanism.png"); plt.close(fig)


if __name__ == "__main__":
    equity(); mechanism()
    print("charts written to", OUT)
