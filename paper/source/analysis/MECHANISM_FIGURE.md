# Rebuild the compilation mechanism display

Run `bash analysis/rebuild_mechanism_figure.sh` with matplotlib, NumPy, Pillow and Ghostscript installed. `PLOT_PYTHON` may select the plotting environment. The script reads `paired_features.csv` and `regimes.csv` from the accompanying evidence, exports editable SVG and high-resolution previews, and outlines PDF glyphs. No planners or statistical experiments run.

Panel (a) plots every fixed-input record at its exact query count and measured gain: 72 points per searcher, 144 total, without horizontal jitter. Hollow circles and crosses distinguish overlapping methods. Both axes use symmetric-log scales (linear thresholds 10 queries and 10 ms); axis bounds contain all observations. Panel (b) retains the three discrete tested query counts, millisecond median gains and IQR; speedup annotations are the corresponding recorded median ratios.
