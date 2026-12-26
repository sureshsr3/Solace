"""Per-login resource measurements. No prompts, results or task identifiers."""
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from threading import Event, Lock, Thread
import time

try:
    import psutil
except ImportError:
    psutil = None

import security_audit as audit

CURRENT_MONITOR = ContextVar("resource_monitor", default=None)
SAMPLE_SECONDS = 2
MIB = 1024 ** 2


@dataclass(frozen=True)
class Snapshot:
    cpu: float
    ram: float
    available: int
    total: int
    rss: int


@dataclass
class Timing:
    count: int = 0
    total: float = 0
    last: float = 0
    maximum: float = 0

    def add(self, seconds):
        self.count += 1
        self.total += seconds
        self.last = seconds
        self.maximum = max(self.maximum, seconds)

    def describe(self):
        if not self.count:
            return "no samples"
        return (f"count {self.count} | avg {self.total / self.count:.3f}s | "
                f"last {self.last:.3f}s | max {self.maximum:.3f}s")


def read_snapshot():
    if psutil is None:
        return None
    memory = psutil.virtual_memory()
    return Snapshot(psutil.cpu_percent(), memory.percent, memory.available,
                    memory.total, psutil.Process().memory_info().rss)


class ResourceMonitor:
    def __init__(self, *, sample=read_snapshot, clock=time.monotonic):
        self.sample = sample
        self.clock = clock
        self.lock = Lock()
        self.stop = Event()
        self.thread = None
        self.snapshot = None
        self.sampled_at = None
        self.capacity = 2
        self.peak_rss = 0
        self.outcomes = Counter()
        self.wait = Timing()
        self.runtime = Timing()
        self.services = {name: Timing() for name in ("local", "embedding", "cloud", "search")}
        self.failures = Counter()

    def refresh(self):
        try:
            sample = self.sample()
        except Exception:
            sample = None
        with self.lock:
            prior = self.capacity
            self.snapshot = sample
            self.sampled_at = self.clock()
            if sample is None:
                self.capacity = 1
            else:
                self.peak_rss = max(self.peak_rss, sample.rss)
                pressure = max(sample.cpu, sample.ram)
                # Leave a five-point gap before admitting more work.
                if pressure >= 95 or (prior == 0 and pressure >= 90):
                    self.capacity = 0
                elif pressure >= 85 or (prior < 2 and pressure >= 80):
                    self.capacity = 1
                else:
                    self.capacity = 2
            capacity = self.capacity
        if prior != capacity:
            audit.record("resources", ("paused", "limited", "resumed")[capacity])

    def _sample_loop(self):
        # psutil measures CPU deltas per calling thread. Prime this thread too.
        if psutil is not None:
            try:
                psutil.cpu_percent()
            except (OSError, psutil.Error):
                pass
        while not self.stop.wait(SAMPLE_SECONDS):
            self.refresh()

    def start(self):
        if self.sample is read_snapshot and psutil is not None:
            # Establish a baseline before admitting saved jobs at login.
            try:
                psutil.cpu_percent()
                self.stop.wait(0.1)
            except (OSError, psutil.Error):
                pass
        self.refresh()
        self.thread = Thread(target=self._sample_loop, daemon=True, name="assistant-resources")
        self.thread.start()

    def close(self):
        self.stop.set()
        if self.thread is not None:
            self.thread.join()

    def worker_limit(self):
        with self.lock:
            return self.capacity

    def task_started(self, ready_at):
        with self.lock:
            self.wait.add(max(0, self.clock() - ready_at))
            return self.clock()

    def task_finished(self, outcome, started=None):
        with self.lock:
            self.outcomes[outcome] += 1
            if started is not None:
                self.runtime.add(max(0, self.clock() - started))

    @contextmanager
    def service(self, name):
        started = self.clock()
        success = False
        try:
            yield
            success = True
        finally:
            with self.lock:
                self.services[name].add(max(0, self.clock() - started))
                if not success:
                    self.failures[name] += 1

    def report(self, states, busy):
        with self.lock:
            sample = self.snapshot
            if sample is None:
                lines = ["System metrics unavailable. Check requirements-monitor.txt."]
            else:
                lines = [
                    f"System CPU {sample.cpu:.1f}% | RAM {sample.ram:.1f}% | "
                    f"{sample.available / MIB:.0f} of {sample.total / MIB:.0f} MiB available",
                    f"Assistant RAM {sample.rss / MIB:.1f} MiB | sampled peak {self.peak_rss / MIB:.1f} MiB "
                    f"| sampled {self.clock() - self.sampled_at:.1f}s ago",
                ]
            mode = ("paused", "limited", "normal")[self.capacity]
            lines.extend([
                f"Background starts: {mode} | capacity {self.capacity} | busy {busy} | "
                f"queued {states['queued']} | scheduled {states['scheduled']}",
                "This login: " + " | ".join(f"{key} {self.outcomes[key]}" for key in
                                            ("completed", "failed", "cancelled", "paused")),
                "Ready queue wait: " + self.wait.describe(),
                "Task runtime: " + self.runtime.describe(),
                "Service latency (including retries, excluding cache hits):",
            ])
            for name, timing in self.services.items():
                lines.append(f"{name}: {timing.describe()} | unsuccessful {self.failures[name]}")
            return "\n".join(lines)


@contextmanager
def using_monitor(monitor):
    token = CURRENT_MONITOR.set(monitor)
    try:
        yield
    finally:
        CURRENT_MONITOR.reset(token)
