"""Local second-pass ranking for short, structured personal memories."""

from collections import Counter
from math import log

from memory_retrieval import tokenize


ALIASES = {
    "prefer": "favorite", "preferred": "favorite", "favourite": "favorite",
    "ide": "editor", "coding": "programming", "developing": "project",
    "os": "operating system",
}
FILLER = {"which", "am", "are", "does", "normally", "usually", "use", "using"}

# A semantic-only rank tops out at 0.42. Evaluate each signal on its
# own scale so offline aliases and explicit values can still qualify.
MIN_SEMANTIC = 0.76
MIN_FIELD = 0.40
MIN_SUPPORTED_RANK = 0.34
MIN_VALUE_COVERAGE = 0.50


def is_relevant(item, query_terms, value):
    specific = query_terms - {"favorite"}
    if not specific:
        return False

    if (item["semantic_score"] or 0.0) >= MIN_SEMANTIC:
        return True

    field = item["field_score"]
    if field >= MIN_FIELD or (field > 0 and item["rank_score"] >= MIN_SUPPORTED_RANK):
        return True

    value_terms = terms(value) - {"favorite"}
    matches = specific & value_terms
    return bool(matches) and (
        specific <= value_terms or len(matches) / len(value_terms) >= MIN_VALUE_COVERAGE
    )


def terms(text):
    return {
        term
        for word in tokenize(text) - FILLER
        for term in ALIASES.get(word, word).split()
    }


def rerank(query_terms, candidates):
    """Favor specific fields over incidental mentions in stored values."""
    fields = {item["key"]: terms(item["key"]) for item in candidates}
    counts = Counter(term for field in fields.values() for term in field)
    weights = {
        term: 1 + log((1 + len(fields)) / (1 + counts[term]))
        for term in query_terms.union(*fields.values())
    }

    def weight(words):
        return sum(weights[word] for word in sorted(words))

    query_weight = weight(query_terms)
    for item in candidates:
        field = fields[item["key"]]
        shared = field & query_terms
        # A preference verb alone doesn't identify the requested field.
        if shared - {"favorite"}:
            overlap = 2 * weight(shared) / (query_weight + weight(field))
        else:
            overlap = 0.0
        exact = bool(overlap and field == query_terms)
        item["field_score"] = overlap
        item["rank_score"] = (
            0.60 * item["score"] + 0.30 * overlap + 0.10 * exact
        )

    candidates.sort(key=lambda item: (-item["rank_score"], item["key"]))
