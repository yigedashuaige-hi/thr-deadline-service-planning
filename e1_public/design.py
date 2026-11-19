"""Independent deterministic factorial design; no outcome-conditioned generation."""
from dataclasses import dataclass,replace
from itertools import product
from hybrid_benchmark.benchmark_registry import BenchmarkEntry,Split
from hybrid_benchmark.scenario import Seeds
from hybrid_benchmark.benchmark_generator import generate as generate_e0
from hybrid_benchmark.randomness import uniform
from .environment import Region,Spec,Prediction
from . import ID,BENCHMARK

CATEGORIES=('C0-dynamic-control','C1-correlated-fire','C2-road-and-sites','C3-compound')
E0_FAMILIES=('control','dynamic_multi_route','transition_constrained','cross_modal')

@dataclass(frozen=True,slots=True)
class Entry:
    index:int
    suite:str
    category:str
    intensity:str
    entry:BenchmarkEntry


def entries(suite='main'):
    if suite=='main':
        matrix=product(range(4),('parallel','ladder'),range(3),(1,2,3),('low','high'),range(4));base=600_000_000
    elif suite=='degradation':
        # 4×2×3×2×2=96 bases; deadline index balanced by (scale+replicate+category)%3.
        matrix=((c,t,(s+r+c)%3,s,h,r) for c,t,s,h,r in product(range(4),('parallel','ladder'),(1,2,3),('low','high'),range(2)));base=610_000_000
    elif suite in ('development','development-v2'):
        matrix=((c,t,(c+j)%3,1+2*j,('low','high')[(c+j)%2],0) for c in range(4) for j,t in enumerate(('parallel','ladder')));base=599_000_000 if suite=='development' else 599_100_000
    elif suite=='mechanism':
        matrix=((c,t,(c+s)%3,s,('low','high')[(c+s)%2],0) for c,t,s in product(range(4),('parallel','ladder'),(1,2,3)));base=620_000_000
    else:raise ValueError(suite)
    result=[]
    for i,(c,t,w,s,h,r) in enumerate(matrix):
        seed=base+4*i
        e=BenchmarkEntry(f'{ID}/{suite}/{i:04d}',Split.DEVELOPMENT if suite in ('development','development-v2','mechanism') else Split.FORMAL,
                         E0_FAMILIES[c],t,Seeds(*(seed+k for k in range(4))),w,s)
        result.append(Entry(i,suite,CATEGORIES[c],h,e))
    return tuple(result)


def generate(item,regime='default'):
    if regime not in ('default','degraded'):raise ValueError(regime)
    e=item.entry;g=generate_e0(e);fork,merge=g.graph.point('fork'),g.graph.point('merge');mid=(fork.x+merge.x)/2
    k=e.seeds.hazard
    onset=2.5+3*uniform(k,'e1-calendar','onset')
    period=11+5*uniform(k,'e1-calendar','period')
    duration=4+3*uniform(k,'e1-calendar','active')
    speed=1.2+uniform(k,'e1-calendar','front-speed')
    intensity=.72 if item.intensity=='low' else 1.
    c=CATEGORIES.index(item.category)
    def region(x0,y0,x1,y1,role,delay=0.,permanent=False):
        return Region(x0,y0,x1,y1,role=role,onset_s=onset+delay,period_s=period,
                      active_s=duration*(.85 if item.intensity=='low' else 1.15),front_speed=speed,intensity=intensity,
                      collapse_s=onset+9 if permanent else 1e9,collapse_chance=.30 if permanent else 0.)
    if c==0:
        # Dynamic low-risk remote control; neither a static nor hidden constant map.
        regions=(region(1,0,3,1,'fire'),region(mid,10,mid+2,12,'smoke'))
        regions=tuple(replace(r,intensity=.12 if item.intensity=='low' else .25) for r in regions)
    elif c==1:
        regions=(region(mid-2,6,mid+2,8,'fire'),region(mid-2,10,mid+4,12,'fire',2),region(merge.x-1,6,merge.x+1,8,'pad',5))
    elif c==2:
        regions=(region(mid,2,mid+2,12,'road'),region(merge.x-1,6,merge.x+1,8,'pad',3),region(mid,10,mid+1,12,'road',7,True))
    else:
        regions=(region(mid,2,mid+2,12,'compound'),region(mid-2,2,mid+4,12,'smoke',2),region(merge.x-1,6,merge.x+1,8,'airspace',5))
    prediction=Prediction(horizon_s=60,perception_noise=.02 if regime=='default' else .08,
                          timing_bias_s=.3 if regime=='default' else 2.,
                          attenuation=1. if regime=='default' else .85,regime=regime)
    return replace(g,scenario=replace(g.scenario,hazard=Spec(tuple(regions)),forecast=prediction,
                                    config_version=BENCHMARK))
