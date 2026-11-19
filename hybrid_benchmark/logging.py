"""Trusted metrics sink; output is never a planner input."""
from dataclasses import asdict, is_dataclass
import json
import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def canonical(value) -> str:
    return json.dumps(asdict(value) if is_dataclass(value) else value,
                      sort_keys=True, separators=(",", ":"), allow_nan=False)


def output_path(path: str | Path) -> Path:
    path = Path(path)
    if not path.is_absolute():
        path = PROJECT_ROOT / path
    path = path.resolve()
    # Resolve symlinks before comparing, including the results directory itself.
    root = PROJECT_ROOT / "results"
    if root.resolve() != root or path == root or root not in path.parents:
        raise ValueError("Output must be a new subdirectory of this project's results/")
    return path


class EpisodeLogger:
    def __init__(self, path: str | Path, manifest: dict, episode_id: str):
        self.path = output_path(path)
        self.path.mkdir(mode=0o700, parents=True, exist_ok=False)
        self._episode_id = episode_id
        self._last_time = 0.0
        self._sequence = 0
        self._write_file("manifest.json", canonical(manifest) + "\n")
        fd = os.open(self.path / "events.jsonl", os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        self._events = os.fdopen(fd, "w", encoding="utf-8")

    def _write_file(self, name: str, text: str):
        fd = os.open(self.path / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)

    def record(self, event_type: str, sim_time: float, payload):
        if sim_time < self._last_time - 1e-8:
            raise ValueError("Logger must use monotonically ordered episode clock timestamps")
        self._last_time = sim_time
        value = asdict(payload) if is_dataclass(payload) else payload
        event = dict(schema_version="hybrid-benchmark-v1", episode_id=self._episode_id,
                     sequence=self._sequence, sim_time=sim_time, event_type=event_type, payload=value)
        self._events.write(canonical(event) + "\n")
        self._events.flush()
        self._sequence += 1

    def finish(self, summary: dict):
        self.record("episode_end", summary["sim_time"], summary)
        self._write_file("summary.json", canonical(summary) + "\n")

    def close(self):
        self._events.close()
