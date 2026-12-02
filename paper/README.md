# Manuscript and technical supplement

- [ICAPS paper](ICAPS_Paper.pdf)
- [Technical supplement](Technical_Supplement.pdf)
- [Editable LaTeX](source/icaps/)

The main paper has 8 pages in total, with non-reference content ending on page 8, and four figures. The supplement contains the complete mathematical arguments, E0/E1 statistical families and results, and the controlled window-compilation workload matrix. Its availability link points to this anonymous artifact.

With a standard TeX Live installation including the required AAAI/newtx packages, compile the flattened sources with:

```bash
cd paper/source/icaps
latexmk -pdf -interaction=nonstopmode -halt-on-error paper.tex
latexmk -pdf -interaction=nonstopmode -halt-on-error supplement.tex
```

The supplied PDFs were built in an isolated writing environment; the experiment runtime is independent of TeX.

The anonymous main paper uses the official AAAI-27 submission mode and the October 2026 Author Kit. All PDF fonts are embedded Type 1; vector figure PDFs use outlined text where needed, with editable SVG sources included. The complete query-study streams and reconstruction code are in [`data/compilation_regimes/`](../data/compilation_regimes/).
