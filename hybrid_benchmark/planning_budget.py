"""Common Linux/Docker wall-time safety guard; does not advance episode time."""
import math
import signal
import threading
import time
from contextlib import contextmanager


WALL_TIME_CAP_S = 5.0


class PlanningTimeout(TimeoutError):
    pass


@contextmanager
def planning_budget(seconds=WALL_TIME_CAP_S):
    if not math.isfinite(seconds) or seconds <= 0:
        raise ValueError("Planning cap must be finite and positive")
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError("The standard Docker planning guard requires the main thread")
    handler = signal.getsignal(signal.SIGALRM)
    previous = signal.getitimer(signal.ITIMER_REAL)
    started = time.perf_counter()
    def expire(*_):
        raise PlanningTimeout("planning_wall_time_cap")
    signal.signal(signal.SIGALRM, expire)
    signal.setitimer(signal.ITIMER_REAL, min(seconds, previous[0]) if previous[0] else seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, handler)
        if previous[0]:
            signal.setitimer(signal.ITIMER_REAL, max(1e-6, previous[0] - (time.perf_counter() - started)), previous[1])
