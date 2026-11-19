#!/usr/bin/env bash
set -euo pipefail
project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
image_id=sha256:bfccb67d3ec25092f63e3cf743062a3319e11a42e21e34b6d2dbaaca44a57c22
interactive=()
if [[ "${1:-}" == --interactive ]]; then
  interactive=(-it)
  shift
fi
if [[ $# == 0 ]]; then set -- python3 -m unittest discover -s tests -v; fi
exec docker run --rm --pull never --network none --read-only \
  --cap-drop ALL --security-opt no-new-privileges \
  --user "$(id -u):$(id -g)" --tmpfs /tmp:rw,nosuid,nodev,size=64m \
  --env PYTHONDONTWRITEBYTECODE=1 --env PYTHONHASHSEED=0 \
  --env "HYBRID_STANDARD_IMAGE=${image_id}" \
  --mount "type=bind,src=${project_root},dst=/workspace" \
  --workdir /workspace --entrypoint /usr/bin/env "${interactive[@]}" "$image_id" "$@"
