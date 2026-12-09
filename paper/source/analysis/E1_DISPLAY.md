# E1 display export

`python3 analysis/rebuild_e1_display.py` exports the existing editable `figures/Figure9_E1_ICAPS_Refined.svg` with librsvg, Cairo and Ghostscript. The script normalizes the displayed Ground-only THR method label. All underlying marks, confidence-interval endpoints, coordinates, scales, numeric text and method order remain unchanged. The PDF contains vector paths; no experiment or statistical analysis is invoked.
