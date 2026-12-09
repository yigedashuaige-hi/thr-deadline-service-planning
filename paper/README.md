# Manuscript and technical supplement — v1.0

- [ICAPS paper](ICAPS_Paper.pdf)
- [Technical supplement](Technical_Supplement.pdf)
- [Editable LaTeX](source/icaps/)
- [ICAPS submission bundle](ICAPS_Submission.zip)
- [Plain-text abstract](Abstract.txt)
- [Release manifest](RELEASE.json)

Scientific code and evidence remain in release **v1.0**; `RELEASE.json` identifies the current submission PDFs and their hashes. The main paper contains four figures; its non-reference content ends on page 8. The supplement provides full proofs, statistical comparisons, recorded cases and query-compilation evidence. Method entry points and experimental provenance are linked from the repository README.

Compile the sources with the official AAAI-27 Author Kit and standard TeX Live/newtx dependencies:

```bash
cd paper/source/icaps
latexmk -pdf -interaction=nonstopmode -halt-on-error paper.tex
latexmk -pdf -interaction=nonstopmode -halt-on-error supplement.tex
```

All PDF fonts are embedded Type 1. Figure PDFs use vector paths with editable SVG sources. Figure 1 is explicitly schematic; Figures 2–4 use recorded data. Figure 3 displays the Ground-only THR label consistently; `source/analysis/E1_DISPLAY.md` describes its vector export. Export instructions and evidence mappings are in `source/analysis/` and `docs/PAPER_MAP.md`. Supplement Figures S6/S7 retain their high-resolution PNG originals because an exact plotting source is unavailable.

This is the final submission release. Subsequent changes are restricted to scientific, data or citation errors, anonymity leaks, format violations or compilation failures.
