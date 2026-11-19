"""Independent research identity. Frozen v1/v2/baseline factories unchanged."""
from .planner import THRV3Planner

def make_thr_v3():
    from .adapter import THRV3Adapter
    return THRV3Adapter()
