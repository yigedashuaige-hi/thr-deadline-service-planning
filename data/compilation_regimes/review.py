"""Deterministic raw/source arithmetic checks, same executor; no reviewer agents."""
import csv,json,hashlib,math
from pathlib import Path
from collections import defaultdict
R=Path(__file__).resolve().parent
def digest(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def run():
    f=json.loads((R/'freeze.json').read_text())
    for p,h in f['sources'].items():assert digest(p)==h,p
    ledger=[json.loads(x) for x in (R/'stream-ledger.jsonl').read_text().splitlines()]
    assert len(ledger)==3840
    allraw={};by=defaultdict(list)
    for p in sorted((R/'streams').glob('*.json')):
        x=json.loads(p.read_text());assert not x['error'];by[x['workload'],x['instrumented']].append(x)
        allraw[str(p.relative_to(Path.cwd()))]=digest(p)
        if x['instrumented']:
            init=sum(z['init_ns'] for z in x['phases']);queries=sum(z['total_ns'] for z in x['query_measurements'])
            assert x['total_ns']>=init+queries
            assert all(z['total_ns']==z['build_ns']+z['nonbuild_ns'] for z in x['query_measurements'])
    assert len(allraw)==1920
    for a,b in zip(ledger[::2],ledger[1::2]):
        assert a['event']=='STARTED' and b['event']=='CLOSED' and a['name']==b['name'] and b['error'] is None
    for key,xs in by.items():
        assert len({x['result_sha256'] for x in xs})==1,key
        assert len(xs)==(2 if key[1] else 6)
    old=Path('results/phase9-e1-public-v1/mechanism')
    for folder in ('timings','profiles'):
        for p in sorted((old/folder).glob('*.json')):allraw[str(p)]=digest(p)
    (R/'RAW_SOURCE_BINDINGS.json').write_text(json.dumps(allraw,indent=2)+'\n')
    out=dict(status='PASSED',review_type='same-executor deterministic raw/clock/source check',
        frozen_source_and_input_bindings=len(f['sources']),raw_bindings=len(allraw),
        workload_groups=len(by),streams=1920,ledger_entries=3840,
        result_sequence_mismatches=0,disjoint_clock_mismatches=0,
        new_mission_runs=0,new_physics_worlds=0,original_source_hashes_unchanged=True,
        protocol_deviation='Original input-load/asset-preparation wall times not logged; explicitly UNKNOWN, no cold-start claim')
    (R/'REVIEW.json').write_text(json.dumps(out,indent=2)+'\n');print(json.dumps(out,indent=2))
if __name__=='__main__':run()
