"""Bounded session performance samples for exact, ordered report plans."""
from collections import OrderedDict, deque
from fractions import Fraction
from statistics import median


class SkillPerformance:
    MAX_PLANS = 64
    WINDOW = 20
    MIN_RUNS = 3

    def __init__(self):
        self.adaptive = False
        self.samples = OrderedDict()

    def record(self, plan, elapsed, success):
        history = self.samples.setdefault(plan, deque(maxlen=self.WINDOW))
        history.append((elapsed, success))
        self.samples.move_to_end(plan)
        if len(self.samples) > self.MAX_PLANS:
            self.samples.popitem(last=False)

    def forget(self, name):
        for plan in list(self.samples):
            if any(key == name for key, _ in plan):
                del self.samples[plan]

    def describe(self):
        mode = "on" if self.adaptive else "off"
        lines = [f"Adaptive routing {mode} | last {self.WINDOW} runs per plan"]
        if not self.samples:
            return lines[0] + "\nNo skill runs this session."
        lines.append("Skill plan | runs | failures | median successful time")
        for plan, history in reversed(self.samples.items()):
            times = [elapsed for elapsed, success in history if success]
            latency = f"{median(times) * 1000:.3f} ms" if times else "n/a"
            label = " -> ".join(name for name, _ in plan)
            lines.append(f"{label} | {len(history)} | {len(history) - len(times)} | {latency}")
        return "\n".join(lines)

    def choose(self, matches, enabled):
        if not self.adaptive or not 2 <= len(matches) <= 3:
            return None
        ranked = []
        for names in matches:
            plan = tuple((name, enabled[name]) for name in names)
            history = self.samples.get(plan, ())
            if len(history) < self.MIN_RUNS:
                return None
            times = [elapsed for elapsed, success in history if success]
            ranked.append((Fraction(len(times), len(history)), median(times) if times else float("inf"), names))
        ranked.sort(key=lambda row: (-row[0], row[1]))
        rate, latency, names = ranked[0]
        second_rate, second_latency, _ = ranked[1]
        if rate < Fraction(4, 5):
            return None
        if rate - second_rate >= Fraction(1, 10):
            return names, "Higher recent success rate"
        if rate == second_rate and second_latency - latency >= max(0.001, 0.2 * second_latency):
            return names, "Lower median execution time"
        return None
