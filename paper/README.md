# Manuscript and technical supplement

- [ICAPS paper](ICAPS_Paper.pdf)
- [Technical supplement](Technical_Supplement.pdf)
- [Editable LaTeX](source/icaps/)

The main paper has 8 pages in total, with non-reference content ending on page 7, and four figures. The supplement contains the complete mathematical arguments, original statistical families, failure/resource tables and reproduction mapping. Its availability link points to this anonymous artifact.

With a standard TeX Live installation including the required AAAI/newtx packages, compile the flattened sources with:

```bash
cd paper/source/icaps
latexmk -pdf -interaction=nonstopmode -halt-on-error paper.tex
latexmk -pdf -interaction=nonstopmode -halt-on-error supplement.tex
```

The supplied PDFs were built in an isolated writing environment; the experiment runtime is independent of TeX.
