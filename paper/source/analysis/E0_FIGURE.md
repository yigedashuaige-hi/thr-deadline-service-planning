# Rebuild the E0 comparison display

`plot_compilation_integration.py:e0_figure` reproduces the paired E0 delivery intervals and complete-decision p90 values displayed in the paper. Only panel layout, axis-label wrapping and tick density differ from the preceding display. Point estimates, interval endpoints, method order and log-axis domain are unchanged.

With the recorded plotting dependencies (`matplotlib`, `numpy`, Pillow) and Ghostscript available:

```bash
bash analysis/rebuild_e0_figure.sh
```

`PLOT_PYTHON` may select a Python environment containing the plotting dependencies. The script writes editable SVG, PNG/TIFF previews and a vector PDF with glyph outlines. It does not execute a planner, recompute statistics or modify evidence tables. The paper uses the outlined PDF; preview inspection should also use a PDF render.
