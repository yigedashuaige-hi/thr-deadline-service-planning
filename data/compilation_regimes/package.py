"""Bind and package completed evidence without invoking a measurement runner."""
from pathlib import Path
import hashlib
import json
import zipfile

ROOT = Path(__file__).resolve().parent


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    review = json.loads((ROOT / 'REVIEW.json').read_text())
    assert review['status'] == 'PASSED'
    for relative, expected in json.loads((ROOT / 'RAW_SOURCE_BINDINGS.json').read_text()).items():
        assert sha(Path(relative)) == expected, relative
    demand = json.loads((ROOT / 'existing/closed_loop_demand_source.json').read_text())
    assert sha(Path(demand['source'])) == demand['sha256']
    for relative, expected in json.loads((ROOT / 'figures/SOURCES.json').read_text()).items():
        assert sha(ROOT / relative) == expected, relative
    assert json.loads((ROOT / 'figures/figure-source-check.json').read_text())['summary']['ready']
    fonts = json.loads((ROOT / 'figures/pdf-text-audit.json').read_text())
    assert len(fonts) == 3 and all(x['auditable'] and not x['below_minimum_count'] for x in fonts.values())
    status = {
        'status': 'COMPLETE_MECHANISM_SUPPLEMENT',
        'study': ROOT.name,
        'completed_local_date': '2026-12-02',
        'interpretation': 'Exposed fixed-input analysis plus controlled predicate streams; descriptive, not new mission outcomes',
        'paired_workloads': 240,
        'predicate_calls': 83136,
        'new_mission_runs': 0,
        'new_physics_worlds': 0,
        'mcts_budget_sweep': 'DEFERRED',
        'source_data_unchanged': True,
        'preparation_timers': 'UNKNOWN: omitted; no complete cold-start claim',
        'review': 'Same-executor deterministic verification; not an independent scientific review',
    }
    (ROOT / 'DELIVERY.json').write_text(json.dumps(status, indent=2) + '\n')
    files = sorted(p for p in ROOT.rglob('*') if p.is_file() and p.name != 'ARTIFACT_SHA256.json' and '__pycache__' not in p.parts)
    manifest = {str(p.relative_to(ROOT)): sha(p) for p in files}
    (ROOT / 'ARTIFACT_SHA256.json').write_text(json.dumps(manifest, indent=2) + '\n')
    archive = ROOT.parent / (ROOT.name + '-evidence.zip')
    with zipfile.ZipFile(archive, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as out:
        for p in files + [ROOT / 'ARTIFACT_SHA256.json']:
            out.write(p, str(Path(ROOT.name) / p.relative_to(ROOT)))
    with zipfile.ZipFile(archive) as inp:
        assert inp.testzip() is None
    archive.with_suffix('.zip.sha256').write_text(sha(archive) + '  ' + archive.name + '\n')
    print(json.dumps(dict(status=status['status'], files=len(manifest), archive=str(archive), archive_bytes=archive.stat().st_size), indent=2))


if __name__ == '__main__':
    main()
