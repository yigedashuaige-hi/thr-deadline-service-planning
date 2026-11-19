"""Independent THR-v2; never changes the paper1-baselines-v1 frozen factory."""
from .planner import THRV2Planner


def make_thr_v2():
    """Common BenchmarkPlanner adapter for a future separately frozen protocol."""
    # Import the trusted runner adapter only when requested. Importing the core
    # planner itself never imports scenario, registry, logger or runtime owners.
    from .adapter import THRV2Adapter
    return THRV2Adapter()


__all__ = ("THRV2Planner", "make_thr_v2")
