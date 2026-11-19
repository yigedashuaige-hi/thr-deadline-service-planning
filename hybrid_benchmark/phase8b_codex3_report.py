"""Read-only evidence presentation; no experiment or planner entry points."""
from collections import Counter
import csv
import difflib
import json
from pathlib import Path
import re
from .phase8b_codex3_audit import OUT,C1,METHODS,read,check,save,csv_save
from .phase8b_codex3_materials import LABELS


def write(name,text):
    p=OUT/name;p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('x') as f:f.write(text.rstrip()+'\n')


def tables():
    p=read(OUT/'statistics.json')['results']['7.6'];review=[];revised=OUT/'revised'
    old_labels=dict(zip(METHODS,('Static','Forward','Hybrid A*','BM-MCTS','THR-v1','THR-v2','Ground-only (v1)')))
    content={}
    success=[];paired=[];compute=[]
    for m in METHODS:
        v=[]
        for s in ('nominal','stress'):
            r=p[s]['overall'][m];lo,hi=r['success_ci95']
            v.append(rf"{r['successes']}/{r['n']} ({100*r['success_estimate']:.1f}\%; [{100*lo:.1f},{100*hi:.1f}])")
        success.append([old_labels[m],*v])
    for s in ('nominal','stress'):
        for m in METHODS:
            r=p[s]['overall'][m];d=r['planning_latency_per_call_ms'];e=r['secondary']['planning_latency_total_ms']
            compute.append([s,old_labels[m],f"{d['median']:.1f}/{d['p90']:.1f}/{d['max']:.1f}",f"{e['mean']:.1f}/{e['p90']:.1f}/{e['max']:.1f}",str(r['episode_cap']['count']),str(r['unknown']['count'])])
            if m!='thr_v2':
                c=p[s]['comparisons'][m];d=c['success_difference'];lo,hi=d['ci95']
                paired.append([s,old_labels[m],f"{100*d['mean']:+.2f} [{100*lo:.2f},{100*hi:.2f}]",f"{c['left_only_success']}/{c['right_only_success']}",'descriptive' if c['p_holm'] is None else f"{c['p_holm']:.3g}"])
    settings=[('success_table',success,'lrr','Method & Nominal & Stress','All frozen methods; success / entries; Wilson 95 percent CI. Strata are separate.'),
        ('paired_table',paired,'llrrr',r'Stratum & v2 minus & Difference pp [paired95\% CI] & v2-only/other-only & Holm p','Pointwise paired bootstrap CIs are not simultaneous. Only the three original nominal tests use Holm. Ground-only v1 contrasts confound version and modes.'),
        ('compute_table',compute,'llrrrr','Stratum & Method & Call p50/p90/max ms & Episode mean/p90/max ms & Cap episodes & UNKNOWN episodes','All calls and episodes retained. Different callsets are not matched independent units. Expanded-state and simulation budgets are different work units.')]
    for name,rs,cols,header,note in settings:
        original=(C1/f'{name}.tex').read_text()
        actual=[line.strip().removesuffix(r'\\').strip().split(' & ') for line in original.splitlines() if ' & ' in line][1:]
        check(actual==rs,f'Original TeX rounded numeric rows disagree: {name}')
        for row in rs:
            for j,v in enumerate(row):
                for m in METHODS:
                    if v==old_labels[m]:row[j]=LABELS[m];break
        text='% '+note+'\n'+r'\begin{tabular}{'+cols+'}\n\\hline\n'+header+r' \\'+'\n\\hline\n'+'\n'.join(' & '.join(r)+r' \\' for r in rs)+'\n\\hline\n\\end{tabular}\n'
        check(text.count(r'\begin{tabular}')==text.count(r'\end{tabular}')==1,'TeX environment')
        for row in text.splitlines():
            if ' & ' in row:check(row.count('&')==len(cols)-1 and row.endswith(r'\\'),'TeX columns')
        write(f'revised/{name}.tex',text)
        write(f'{name}.diff',''.join(difflib.unified_diff(original.splitlines(True),text.splitlines(True),fromfile='Codex1/'+name+'.tex',tofile='Codex3/revised/'+name+'.tex')))
        review.append(dict(file=name+'.tex',rows=len(rs),numerical_status='MATCH',revision='names and explanatory headers/comments only',compile='not run: no TeX engine in standard image or host; structural checks only'))
    csv_save('latex_checks.csv',review)


def hf_readonly():
    root=Path('results/phase8a-comprehensive-20261020-v1');p=root/'fee-r2-compact-three-ground'
    ledger_before=(root/'physics-budget.json').read_bytes();ledger=json.loads(ledger_before)
    c=read(p/'final-fee-clock.json');f=c['public_fees'];events=f['actual_events'];counts=Counter()
    for e in events:
        check(e['ns']==e['mission_after_ns']-e['mission_before_ns'],'fee ns ownership')
        counts[e['role']]+=e['ns']
    check(sum(counts.values())==f['total_paid_ns']==886635074,'fee total')
    check(all(counts[k]==v for k,v in f['category_paid_ns'].items()),'fee categories')
    check(abs(c['mission_elapsed_s']-c['simulator_elapsed_s']-f['total_paid_ns']/1e9)<1e-10,'mission clock')
    result=[]
    for name in ('g0','g1','g2'):
        r=read(p/(name+'.json'))['result']
        result.append({k:r[k] for k in ('segment_id','predicted_s','actual_s','error_s','timing_reference_pass','terminal_status','endpoint_error_m','tracking_max_m','cross_track_max_m')})
    used=Counter(x['stage'] for x in ledger['attempts'] if 'SPAWNED' in x['states'])
    check(used==dict(development=3),'existing physics consumption')
    check((root/'physics-budget.json').read_bytes()==ledger_before,'ledger changed during offline read')
    save('hf_readonly_checks.json',dict(source=str(p),fee_events=len(events),fee_categories_ns=dict(counts),total_paid_ns=f['total_paid_ns'],
        mission_elapsed_s=c['mission_elapsed_s'],physics_elapsed_s=c['simulator_elapsed_s'],macros=result,
        note='actual_s is whole macro mission time, not pure physical traversal. real_planning_elapsed_s includes all nonexecution categories; PLANNING itself is zero.',
        ledger_existing_spawned=dict(used),ledger_unchanged_during_check=True,new_worlds=0,remaining=dict(development=9,fresh=24,final=14),
        physical_success_upper_ns=f['physical_success_upper_ns'],certification='NOT_CERTIFIED'))


def section():
    """Convert the reviewed Markdown source to a plain integration fragment."""
    def escape(s):
        for a,b in [('→',' to '),('−','-'),('–','--'),('—','---'),('×',r' $\times$ '),('≤',r' $\leq$ ')]:
            s=s.replace(a,b)
        links=[]
        def link(m):
            links.append((m[1],m[2]));return 'LINKTOKEN'+str(len(links)-1)+'TOKEN'
        s=re.sub(r'\[([^\]]+)\]\(([^)]+)\)',link,s)
        for a,b in [('_',r'\_'),('%',r'\%'),('&',r'\&'),('#',r'\#')]:s=s.replace(a,b)
        s=re.sub(r'`([^`]+)`',r'\\texttt{\1}',s)
        s=re.sub(r'\*\*([^*]+)\*\*',r'\\textbf{\1}',s)
        for i,(label,url) in enumerate(links):
            s=s.replace('LINKTOKEN'+str(i)+'TOKEN',r'\href{'+url.replace('_',r'\_')+'}{'+label+'}')
        return s
    lines=(OUT/'revised/paper1_experiments.md').read_text().splitlines();index=1
    out=['% Integration fragment; requires hyperref. Compilation not verified.',r'\section{Experimental Evaluation}']
    while index<len(lines):
        line=lines[index]
        if line.startswith('## '):out.append(r'\subsection{'+line[3:]+'}')
        elif line.startswith('|'):
            block=[]
            while index<len(lines) and lines[index].startswith('|'):
                block.append(lines[index]);index+=1
            out.extend([r'\begin{center}',r'\begin{tabular}{lrr}',r'\hline'])
            for j,row in enumerate(block):
                out.append(r'\hline' if j==1 else ' & '.join(escape(v.strip()) for v in row.strip('|').split('|'))+r' \\')
            out.extend([r'\hline',r'\end{tabular}',r'\end{center}']);continue
        else:out.append(escape(line))
        index+=1
    # This derived presentation file may be refreshed after editorial Markdown changes.
    (OUT/'revised/paper1_experiments.tex').write_text('\n'.join(out)+'\n')


def main():
    check(read(OUT/'statistics.json')['status']=='MATCH' and read(OUT/'export_checks.json')['status']=='MATCH','unresolved evidence audit')
    tables();hf_readonly()

if __name__=='__main__':main()
