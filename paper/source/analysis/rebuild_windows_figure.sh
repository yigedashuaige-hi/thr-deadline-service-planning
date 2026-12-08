#!/usr/bin/env bash
# Re-export the task and window-construction schematic; no planner or statistical analysis is invoked.
set -euo pipefail
figure_root=$(cd -- "$(dirname -- "$0")/.." && pwd)
command -v gs >/dev/null
"${PLOT_PYTHON:-python3}" - "$figure_root" <<'PY'
import sys
from pathlib import Path
root=Path(sys.argv[1]);sys.path.insert(0,str(root/'analysis'))
from plot_compilation_integration import window_schematic
window_schematic()
PY
figure_tmp=$(mktemp --suffix=.pdf)
trap 'rm -f "$figure_tmp"' EXIT
gs -q -dBATCH -dNOPAUSE -sDEVICE=pdfwrite -dNoOutputFonts \
  -sOutputFile="$figure_tmp" "$figure_root/figures/Figure3_Departure_Windows.pdf"
cp "$figure_tmp" "$figure_root/figures/Figure3_Departure_Windows.pdf"
