# Rebuild the task and departure-window schematic

Run `bash analysis/rebuild_windows_figure.sh` with matplotlib, NumPy, Pillow and Ghostscript. `PLOT_PYTHON` may select the plotting environment. Exports include editable SVG, an outlined vector PDF and high-resolution previews. No planners, experiments or statistical routines run.

Panel (a) is a schematic rescue: a road open at departure is forecast to close before arrival, and an aerial alternative requires takeoff, landing and Ground service before the deadline while preserving the battery reserve. It has no measured times or claimed experimental outcome. Panels (b) and (c) retain the sampled-requirement notation and illustrative interval construction. The half-open drawing is translated to inclusive integer-nanosecond endpoints by the boundary semantics described in the paper.
