"""Typeset the retained 30-cell descriptive occupancy-workload matrix."""
import csv
from pathlib import Path

root = Path(__file__).resolve().parents[3]
here = Path(__file__).resolve().parents[1]
src = here / "evidence/compilation/regimes.csv"
if not src.exists():
    src = root / "results/paper1-compilation-regimes-v1/new/regimes.csv"
dst = (here / "shared" if (here / "shared").exists() else here) / "compilation_regime_table.tex"
with src.open() as f:
    rows = list(csv.DictReader(f))
assert len(rows) == 30
family = {"long_ground": "Long G", "short_ground": "Short G", "vertical": "Vertical"}
with dst.open("w") as f:
    f.write(r"""\begingroup\small
\begin{longtable}{lrrcclrr}
\caption{All 30 controlled occupancy-workload cells. Each row summarizes eight public instances reused across workload conditions. Gain is Direct minus Windows stream time in milliseconds, based on three timing repeats per evaluator; positive values favor Windows. $U$ is the number of distinct actions, $R$ marks one forecast replacement, and $F$ marks the forced nextafter fallback arithmetic (otherwise standard binary64, $C$). Wins count instances whose three-repeat median favors Windows.}\label{tab:compilation-regimes}\\
\toprule Family&$N$&$U$&$R$&Arithmetic&Gain (ms)&Speedup&Wins/8\\\midrule\endfirsthead
\toprule Family&$N$&$U$&$R$&Arithmetic&Gain (ms)&Speedup&Wins/8\\\midrule\endhead
""")
    for r in rows:
        vals = [family[r["family"]], r["queries"], r["unique"],
                "Yes" if r["refresh"] == "True" else "No",
                "F" if r["arithmetic"] != "canonical" else "C",
                f'{float(r["median_gain_ms"]):+.2f}',
                f'{float(r["median_speedup"]):.2f}',
                r["workloads_windows_faster"]]
        f.write(" & ".join(vals) + r"\\" + "\n")
    f.write(r"\bottomrule\end{longtable}\endgroup" + "\n")
