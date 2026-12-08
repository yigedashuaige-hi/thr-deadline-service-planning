# Manuscript and technical supplement

- [ICAPS paper](ICAPS_Paper.pdf)
- [Technical supplement](Technical_Supplement.pdf)
- [Editable LaTeX](source/icaps/)
- [ICAPS submission bundle](ICAPS_Submission.zip)
- [Plain-text abstract](Abstract.txt)

The main paper has 9 pages in total, with non-reference content ending on page 8, and four figures. The supplement contains the complete mathematical arguments, E0/E1 statistical families and results, and the controlled window-compilation workload matrix. Its availability link points to this anonymous artifact.

With a standard TeX Live installation including the required AAAI/newtx packages, compile the flattened sources with:

```bash
cd paper/source/icaps
latexmk -pdf -interaction=nonstopmode -halt-on-error paper.tex
latexmk -pdf -interaction=nonstopmode -halt-on-error supplement.tex
```

The supplied PDFs were built in an isolated writing environment; the experiment runtime is independent of TeX.

The anonymous main paper uses the official AAAI-27 submission mode and the October 2026 Author Kit. All PDF fonts are embedded Type 1; vector figure PDFs use outlined text where needed, with editable SVG sources included. The complete query-study streams and reconstruction code are in [`data/compilation_regimes/`](../data/compilation_regimes/).

The ICAPS submission bundle contains only the conference paper, its corresponding technical supplement and the source/figure files needed to compile them. The source version of the experimental planners remains `paper1-final-freeze-20261206-r2`; the manuscript release is identified in `RELEASE.json`.

The current display wraps both E0 axis labels and leaves room for method labels. Its point estimates, confidence-interval endpoints, method order and p90 values are unchanged. Supplement Section 9.1 includes the existing cache-hit/expansion rank-association intervals from `associations.csv`. The plot source and rebuild instructions are in `source/analysis/`.

The current local refinement distinguishes cross-searcher integration, matched-input semantic agreement and controlled-query amortization. Figure 4 plots all 144 fixed-input observations at their exact coordinates, with symmetric-log axes and three recorded speedup annotations; `source/analysis/MECHANISM_FIGURE.md` describes its reproducible export. The experimental code version, mathematical arguments and formal results are unchanged.

Figure 1(a) illustrates the rescue task; it is a schematic rather than a measured execution. Panels (b)/(c) retain the departure-window construction. Rebuild instructions are in `source/analysis/WINDOWS_FIGURE.md`. The final experimental narrative distinguishes full-task reasoning, within-searcher Direct/Windows agreement and query amortization. The release is final; subsequent changes are restricted to factual/scientific/data errors, anonymity leaks, format violations or build failures.
