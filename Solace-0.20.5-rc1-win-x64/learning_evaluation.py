"""Local answer diagnostics. Only the existing style ratings persist."""
from collections import Counter


def ratio(count, total):
    return f"{count}/{total} ({count/total:.0%})" if total else "no data"


class Evaluation:
    def __init__(self, ratings=None):
        totals = (ratings or {}).values()
        self.baseline = (sum(yes for yes, _ in totals), sum(n for _, n in totals))
        self.answers = Counter()
        self.votes = Counter()

    def record(self, adapted):
        self.answers[adapted] += 1

    def rate(self, adapted, helpful, delta=1):
        self.votes[adapted, helpful] += delta

    def report(self, corrections):
        failures = corrections.failures
        rated = sum(self.votes.values())
        helpful = sum(self.votes[mode, True] for mode in (True, False))
        delivered = sum(self.answers.values())
        checked = corrections.math_passes + failures["arithmetic"]
        blocked = failures["arithmetic"] + failures["empty"] + failures["repeated"]
        total = delivered + blocked + failures["unavailable"] + corrections.hits
        prior_yes, prior_total = self.baseline
        lines = [
            f"Local learning session | {total} requests",
            f"Model answers {delivered} | correction matches {corrections.hits} | "
            f"withheld {blocked} | unavailable {failures['unavailable']}",
            f"Numeric checks passed: {ratio(corrections.math_passes, checked)}",
            f"Empty replies {failures['empty']} | repeated mistakes {failures['repeated']} | "
            f"user flags {failures['reported']}",
            f"Rating coverage: {ratio(rated, delivered)}",
            f"Helpful this session: {ratio(helpful, rated)}",
            f"Helpful before this session: {ratio(prior_yes, prior_total)}",
        ]
        for adapted, label in ((False, "Manual"), (True, "Adapted")):
            yes = self.votes[adapted, True]
            count = yes + self.votes[adapted, False]
            lines.append(f"{label} style | answers {self.answers[adapted]} | helpful {ratio(yes, count)}")
        if min(rated, prior_total) >= 5:
            change = 100 * (helpful / rated - prior_yes / prior_total)
            lines.append(f"Helpfulness change: {change:+.1f} percentage points")
            if round(change, 1) <= -10:
                lines.append("Helpfulness is down. Compare /learn ratings with /learn profile.")
        else:
            lines.append("Trend needs at least five ratings in each period.")
        if failures["unavailable"]:
            lines.append("Check /recovery for local service failures.")
        if blocked or failures["reported"]:
            lines.append("Review /learn issues before reusing flagged answers.")
        if delivered > rated:
            lines.append("Rate the next answer with /learn helpful or /learn unhelpful.")
        return "\n".join(lines)
