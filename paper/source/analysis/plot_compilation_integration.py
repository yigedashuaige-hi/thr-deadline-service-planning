"""Rebuild Paper 1 mechanism displays from retained data and declared schematics.

Figure 1 is an illustrative construction, not an experimental observation.
Figure 2 uses the published E0 contrast and call summaries. Figure 4 uses
retained fixed-input and controlled-query CSV rows without rerunning planners.
"""
from __future__ import annotations

import csv
from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Circle, Rectangle

HERE = Path(__file__).resolve().parents[1]
EVIDENCE = HERE / "evidence/compilation"
STUDY = HERE.parent.parent / "results/paper1-compilation-regimes-v1"
OUT = HERE / "figures"


def study_file(part):
    local = EVIDENCE / Path(part).name
    return local if local.exists() else STUDY / part
TEAL = "#008f84"
ORANGE = "#d8912c"
NAVY = "#263b47"
GRAY = "#8d9aa0"
LIGHT = "#e2e8e9"

mpl.rcParams.update({
    "font.family": "sans-serif",
    "font.sans-serif": ["DejaVu Sans", "Liberation Sans", "Arial"],
    "font.size": 8,
    "axes.titlesize": 9,
    "axes.labelsize": 8,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "svg.fonttype": "none",
    "pdf.fonttype": 42,
    "savefig.facecolor": "white",
})


def save(fig, name):
    fig.savefig(OUT / f"{name}.svg", bbox_inches="tight", pad_inches=.08)
    fig.savefig(OUT / f"{name}.pdf", bbox_inches="tight", pad_inches=.08)
    fig.savefig(OUT / f"{name}.png", dpi=600, bbox_inches="tight", pad_inches=.08)
    fig.savefig(OUT / f"{name}.tiff", dpi=600, bbox_inches="tight", pad_inches=.08)
    plt.close(fig)


def window_schematic():
    fig, axes = plt.subplots(1, 3, figsize=(7.2, 2.52),
                             gridspec_kw={"width_ratios": [1.0, 1.12, 1.46]})
    fig.subplots_adjust(left=.04, right=.985, bottom=.15, top=.85, wspace=.3)
    a, b, c = axes
    for ax in axes:
        ax.set_facecolor("white")
    a.set_title("(a) Deadline–service rescue", loc="left", color=NAVY, fontweight="bold")
    a.set_xlim(0, 10); a.set_ylim(-.6, 3.15); a.axis("off")
    a.text(.15, 3.02, "Road open now;", fontsize=7.5, color=NAVY)
    a.text(.15, 2.69, "closed before arrival", fontsize=7.5, color=NAVY)
    # A task illustration, not a recorded route or experimental observation.
    a.plot([.65, 2.6], [1.3, 1.3], color=TEAL, lw=2)
    a.plot([2.6, 7.3], [1.3, 1.3], color=GRAY, lw=1.5, ls=":")
    a.plot([7.3, 9.25], [1.3, 1.3], color=TEAL, lw=2)
    a.add_patch(Rectangle((4.1, .99), 1.7, .62, facecolor="#f1c9c3", edgecolor="none", alpha=.8))
    a.plot([4.45, 5.45], [1.08, 1.52], color="#bb5149", lw=1.8)
    a.plot([4.45, 5.45], [1.52, 1.08], color="#bb5149", lw=1.8)
    a.plot([2.6, 3.65, 6.25, 7.3], [1.3, 2.15, 2.15, 1.3],
           color=ORANGE, lw=1.8, ls="--")
    a.text(4.9, 2.34, "Air", ha="center", fontsize=8, color="#976018", weight="bold")
    for x in [.65, 2.6, 7.3, 9.25]:
        a.plot(x, 1.3, "o", ms=4.2, mfc="white", mec=TEAL, mew=1)
    for x, y, label in [(.65, .45, "Start"), (2.6, .83, "Takeoff"),
                         (7.3, .83, "Land"), (9.25, .45, "Target")]:
        a.text(x, y, label, ha="center", fontsize=7.5, color=NAVY)
    a.text(.15, -.15, r"Land, then serve before $D$", fontsize=8, color=NAVY)
    a.text(.15, -.52, "Battery ≥ reserve", fontsize=8, color=NAVY)

    b.set_title("(b) Whole-action requirements", loc="left", color=NAVY, fontweight="bold")
    b.set_xlim(0, 10); b.set_ylim(-.4, 3.15); b.axis("off")
    for y, col, title, marks in [(2.3, TEAL, "Ground move", (1.1, 3.5, 5.9, 8.3)),
                                 (1.35, ORANGE, "Takeoff / Air / landing", (1.1, 4.7, 8.3))]:
        b.text(.2, y+.48, title, color=col, fontsize=8, weight="bold")
        b.plot([marks[0], marks[-1]], [y, y], lw=2, color=col)
        for x in marks:
            b.add_patch(Circle((x, y), .12, color="white", ec=col, lw=1.3))
    b.text(.2, .65, r"$\mathcal{Q}_e=\{(\delta,c,\mu)\}$", fontsize=11, color=NAVY)
    b.text(.2, .17, "offset  ·  swept cell  ·  mode/site test", fontsize=7.2, color=GRAY)
    b.text(.2, -.27, r"Each test uses $P_\mu(c,k_I(z/10^9+\delta))$", fontsize=8.2, color=NAVY)

    c.set_title("(c) Shift, intersect, query", loc="left", color=NAVY, fontweight="bold")
    c.set_xlim(-6.4, 31.5); c.set_ylim(-.6, 4.65)
    c.set_yticks([]); c.set_xticks([0, 5, 10, 15, 20, 25, 30]); c.set_xlabel("Departure time (s)")
    c.spines["left"].set_visible(False)
    for y, label, lo, hi in [(3.6, r"$A_0$", 0, 24), (2.75, r"$A_1$", 8, 30),
                             (1.9, r"$A_2$", 4, 26), (1.05, r"$A_3$", 6, 22)]:
        c.hlines(y, 0, 30, color=LIGHT, lw=5, zorder=1)
        c.hlines(y, lo, hi, color=TEAL, lw=5, zorder=2)
        c.plot([lo], [y], "o", color=TEAL, ms=3.7)
        c.plot([hi], [y], "o", markerfacecolor="white", markeredgecolor=TEAL, ms=3.7)
        c.text(-6, y, label, va="center", color=NAVY, fontsize=9)
    c.hlines(.1, 8, 22, color=ORANGE, lw=6)
    c.text(-6, .1, r"$W_e$", va="center", color=NAVY, fontsize=9)
    c.text(15, .34, r"$[8,22)$", ha="center", fontsize=8, color=ORANGE, weight="bold")
    c.text(-1, 4.27, r"$W_e=\{z\in\mathcal{D}_e:\chi_e\}\cap\bigcap_i A_i$", fontsize=8.5, color=NAVY)
    save(fig, "Figure3_Departure_Windows")


def e0_figure():
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.9), gridspec_kw={"width_ratios": [1.25, 1]})
    fig.subplots_adjust(left=.15, right=.98, bottom=.32, top=.86, wspace=.60)
    a, b = axes
    names = ["Forward", "BM-MCTS-style", "Ground-only THR"]
    nominal = [(16.15, 10.94, 21.35), (2.08, -1.56, 5.73), (39.06, 33.85, 44.27)]
    stress = [(36.46, 31.94, 40.97), (.69, -1.74, 3.12), (59.03, 55.21, 62.85)]
    y = np.arange(3)[::-1]
    for vals, off, color, marker, label in [(nominal, .12, TEAL, "o", "Nominal (192)"),
                                            (stress, -.12, ORANGE, "s", "Stress (288)")]:
        x = np.array([v[0] for v in vals]); low = np.array([v[1] for v in vals]); high = np.array([v[2] for v in vals])
        a.errorbar(x, y+off, xerr=[x-low, high-x], fmt=marker, ms=4.2, capsize=2.5,
                   lw=1.2, color=color, label=label)
    a.axvline(0, ls="--", lw=.8, color=GRAY)
    a.set_yticks(y, names); a.set_xlim(-8, 68)
    a.set_xlabel("THR minus comparator\n(percentage points)")
    a.set_title("(a) Paired delivery difference", loc="left", fontweight="bold", color=NAVY)
    handles, labels = a.get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=2, fontsize=7, frameon=False,
               bbox_to_anchor=(.5, .01))
    b.set_title("(b) Complete-decision p90", loc="left", fontweight="bold", color=NAVY)
    for yy, (nom, stressv) in enumerate([(59.6, 123.6), (494.9, 1736.8), (1421.0, 1691.5)][::-1]):
        b.plot(nom, yy+.11, "o", color=TEAL, ms=4.2)
        b.plot(stressv, yy-.11, "s", color=ORANGE, ms=4.2)
    b.set_yticks(y, ["THR", "Forward", "BM-MCTS-style"])
    b.set_xscale("log"); b.set_xlim(40, 2900)
    b.set_xticks([50, 100, 500, 2000], ["50", "100", "500", "2,000"])
    b.set_xlabel("Complete-decision latency\n(ms; log scale)")
    save(fig, "Figure5_Main_Results")


def regime_figure():
    with study_file("existing/paired_features.csv").open() as f:
        old = list(csv.DictReader(f))
    with study_file("new/regimes.csv").open() as f:
        new = list(csv.DictReader(f))
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 2.65), gridspec_kw={"width_ratios": [1.25, 1]})
    fig.subplots_adjust(left=.1, right=.98, bottom=.25, top=.85, wspace=.35)
    a, b = axes
    for searcher, col, marker in [("THR", TEAL, "o"), ("TD-Astar", ORANGE, "x")]:
        rows = [r for r in old if r["searcher"] == searcher]
        x = np.array([float(r["queries"]) for r in rows])
        y = np.array([float(r["gain_ms"]) for r in rows])
        style = {"facecolors": "none", "edgecolors": col} if marker == "o" else {"c": col}
        a.scatter(x, y, s=21 if marker == "o" else 16, alpha=.65, marker=marker,
                  linewidths=.8, label="TD-A*" if searcher == "TD-Astar" else "THR", **style)
    a.axhline(0, color=GRAY, lw=.75, ls="--")
    a.set_xscale("symlog", linthresh=10); a.set_yscale("symlog", linthresh=10)
    a.set_xlim(-.75, 650); a.set_ylim(-100, 1600)
    a.set_xticks([0, 10, 100, 500], ["0", "10", "100", "500"])
    a.set_xlabel("Occupancy queries per fixed input (symlog)")
    a.set_ylabel("Direct − Windows (ms; symlog)")
    a.set_title("(a) Matched complete decisions", loc="left", fontweight="bold", color=NAVY)
    a.legend(loc="upper left", frameon=False, fontsize=7)
    rows = sorted((r for r in new if r["family"] == "long_ground" and r["unique"] == "1"
                   and r["refresh"] == "False" and r["arithmetic"] == "canonical"),
                  key=lambda r: int(r["queries"]))
    rows = [r for r in rows if int(r["queries"]) <= 32]
    xx = np.array([int(r["queries"]) for r in rows]); med = np.array([float(r["median_gain_ms"]) for r in rows])
    low = np.array([float(r["gain_q25_ms"]) for r in rows]); high = np.array([float(r["gain_q75_ms"]) for r in rows])
    b.errorbar(xx, med, yerr=[med-low, high-med], fmt="o", color=TEAL,
               capsize=3, lw=1.5, markersize=4.2)
    b.axhline(0, color=GRAY, lw=.75, ls="--")
    b.set_xticks(xx); b.set_xlabel("Queries of one long Ground action")
    b.set_ylabel("Median gain and IQR (ms)")
    b.set_title("(b) Controlled query reuse", loc="left", fontweight="bold", color=NAVY)
    # Ratios and millisecond gains are different summaries of the same streams.
    for row, x, y, offset, align in zip(rows, xx, med, [(5, 10), (5, 9), (-5, 12)], ["left", "left", "right"]):
        b.annotate(f"{float(row['median_speedup']):.2f}×", (x, y),
                   xytext=offset, textcoords="offset points", ha=align,
                   fontsize=8, color=NAVY)
    save(fig, "Figure11_Compilation_Regimes")


if __name__ == "__main__":
    window_schematic(); e0_figure(); regime_figure()
