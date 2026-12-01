# Existing-data tail-cost analysis

Descriptive post-hoc analysis, selected before this revision computes intervals. No new performance measurement or hypothesis test. For each of the four conditions, reduce the three process repeats of each input to a median complete-decision time. Resample the 24 independent bases with replacement, retaining their three inputs and the same draws for every condition. Use 10,000 PCG64 draws, seed 771119; NumPy linear quantiles; report the 2.5/97.5 percentile interval of p90(Windows) minus p90(Direct). The 72 inputs and 864 timings are not independent episodes. Original registered statistics are unchanged.

## Recorded E0 Ground travel/service bounds

`e0_ground_bound_counts.py` summarizes `evidence/e0_air_mechanisms.csv` (or `data/paper/e0_air_mechanisms.csv` in the repository). The CSV is the original 480-row `analysis/air-mechanisms.csv` from the frozen E0 study. Filter `pairing == full_only` by nominal/stress: 75/170 instances; count `ground_relaxed_public_completion_exceeds_deadline == True`: 30/137. The bound uses a hazard-ignoring Ground shortest-time relaxation including terminal service, evaluated at THR's first public observation. Each canonical instance ID maps to the original manifest, public-input and event records through `data/raw/INDEX.csv`.

Run `python3 analysis/e0_ground_bound_counts.py`. It reads recorded rows and prints the paired counts.
