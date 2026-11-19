#!/usr/bin/env bash
set -euo pipefail
python3 -m unittest tests.test_thr_v3 tests.test_phase8c tests.test_phase8c_runner tests.test_e1_public tests.test_e1_statistics tests.test_e1_analysis_fixtures tests.test_e1_continuation tests.test_e1_runner -v
