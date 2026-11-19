#!/usr/bin/env bash
set -euo pipefail
release_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
image="${THR_IMAGE:-thr-paper1:reproduction}"
exec docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
 --user "$(id -u):$(id -g)" --tmpfs /tmp:rw,nosuid,nodev,size=512m \
 -e PYTHONDONTWRITEBYTECODE=1 -e PYTHONHASHSEED=0 -e MPLCONFIGDIR=/tmp/matplotlib \
 --mount "type=bind,src=${release_root},dst=/workspace" --workdir /workspace \
 --entrypoint python3 "$image" "$@"
