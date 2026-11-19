"""Data-driven summary plots from the released recorded E0/E1 tables."""
import argparse,csv,json
from pathlib import Path
import numpy as np
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
ROOT=Path(__file__).resolve().parents[1]
def rows(name):return list(csv.DictReader((ROOT/'data'/name).open()))
def main():
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,default=Path('outputs/figures'));a=p.parse_args();a.output.mkdir(parents=True,exist_ok=False)
 plt.rcParams.update({'font.size':9,'pdf.fonttype':42,'svg.fonttype':'none'})
 methods=['THR-Full','TD-Astar-Windows','BM-MCTS-style','Forward','Ground-only-THR'];labels=['THR','TD-A* Windows','BM-MCTS-style','Forward','Ground-only THR'];colors=['#008b80','#3f78a8','#d88c32','#7e8c94','#9b78a5']
 data=rows('e1/methods.csv');rs=[next(r for r in data if r['suite']=='main' and r['method']==m) for m in methods]
 fig,ax=plt.subplots(1,2,figsize=(9,3),layout='constrained')
 rates=np.array([float(r['rate']) for r in rs])*100
 ax[0].barh(labels,rates,color=colors);ax[0].errorbar(rates,range(5),xerr=[[rates[i]-float(r['ci_low'])*100 for i,r in enumerate(rs)],[float(r['ci_high'])*100-rates[i] for i,r in enumerate(rs)]],fmt='none',ecolor='#303030',capsize=2);ax[0].invert_yaxis();ax[0].set(xlabel='Delivery success (%)',title='E1: 576 matched bases')
 ax[1].barh(labels,[float(r['decide_p90_ms']) for r in rs],color=colors);ax[1].invert_yaxis();ax[1].set(xlabel='Complete-decision p90 (ms)',title='All decision calls, including failures')
 for ext in ('pdf','svg','png'):fig.savefig(a.output/f'e1_success_and_compute.{ext}',dpi=200)
 plt.close(fig)
 paired=rows('timing/paired.csv');fig,ax=plt.subplots(figsize=(6.5,3),layout='constrained')
 for name,color in [('THR-Full','#008b80'),('TD-Astar-Windows','#3f78a8')]:
  group=[r for r in paired if r['left']==name];x=[float(r['direct_ms']) for r in group];y=[float(r['windows_ms']) for r in group];ax.scatter(x,y,label='THR' if name=='THR-Full' else 'TD-A*',s=16,alpha=.7,c=color)
 lo,hi=.1,2000;ax.plot([lo,hi],[lo,hi],':',color='gray');ax.set(xscale='log',yscale='log',xlabel='Direct complete-decision latency (ms)',ylabel='Windows complete-decision latency (ms)',title='72 fixed inputs; median of 3 process repeats');ax.legend(frameon=False)
 for ext in ('pdf','svg','png'):fig.savefig(a.output/f'fixed_input_windows.{ext}',dpi=200)
 plt.close(fig)
 e0=json.loads((ROOT/'data/e0/analysis.json').read_text())['statistics']
 e0names=['charged-thr_v3','charged-forward','charged-bm_mcts','charged-thr_v3_air_disabled']
 fig,axes=plt.subplots(1,2,figsize=(9,3),layout='constrained')
 for ax,suite in zip(axes,('nominal','stress')):
  group=[next(r for r in e0 if r['suite']==suite and r['condition']==m) for m in e0names]
  y=np.array([r['rate'] for r in group])*100
  ax.barh(['THR','Forward','BM-MCTS-style','Ground-only THR'],y,color=[colors[i] for i in (0,3,2,4)])
  ax.errorbar(y,range(4),xerr=[[100*(r['rate']-r['ci95'][0]) for r in group],[100*(r['ci95'][1]-r['rate']) for r in group]],fmt='none',ecolor='#303030',capsize=2)
  ax.invert_yaxis();ax.set(xlim=(0,100),xlabel='Delivery success (%)',title=f"E0 {suite}: {group[0]['n']} matched bases")
 for ext in ('pdf','svg','png'):fig.savefig(a.output/f'e0_delivery.{ext}',dpi=200)
 plt.close(fig)
 print('Plots written to',a.output)
if __name__=='__main__':main()
