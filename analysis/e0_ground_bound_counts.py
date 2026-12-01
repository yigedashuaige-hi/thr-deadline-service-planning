"""Summarize the recorded E0 Ground-bound diagnostic by benchmark instance."""
import argparse,csv,json
from pathlib import Path

def main():
    root=Path(__file__).resolve().parents[1]
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--csv',type=Path)
    args=parser.parse_args()
    candidates=[root/'evidence/e0_air_mechanisms.csv',root/'data/paper/e0_air_mechanisms.csv']
    source=args.csv or next((p for p in candidates if p.exists()),candidates[0])
    with source.open(newline='') as f:
        rows=list(csv.DictReader(f))
    if len(rows)!=480 or len({r['base'] for r in rows})!=480:
        raise ValueError('Expected all 480 unique recorded E0 instances')
    output={}
    for suite in ('nominal','stress'):
        selected=[r for r in rows if r['suite']==suite and r['pairing']=='full_only']
        output[suite]={
            'THR_exclusive_deliveries':len(selected),
            'Ground_bound_exceeds_deadline':sum(r['ground_relaxed_public_completion_exceeds_deadline']=='True' for r in selected),
            'THR_exclusive_deliveries_using_Air':sum(r['full_executed_air']=='True' for r in selected)}
    print(json.dumps(output,indent=2))

if __name__=='__main__':main()
