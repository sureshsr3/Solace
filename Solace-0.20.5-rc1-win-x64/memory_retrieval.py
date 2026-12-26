import re
from evidence import memory_prompt, WITHHELD


STOP_WORDS = {
    "what", "is", "my", "the", "a", "an",
    "i", "me", "you", "can", "do", "about",
    "please", "tell", "based", "on", "and"
}


def tokenize(text):

    words = re.findall(
        r"[a-z0-9]+", text.lower()
    )

    return set(words) - STOP_WORDS


class MemoryRetriever:

    def __init__(self, memory):
        self.memory = memory

    def retrieve(self, query, limit=5):

        query_words = tokenize(query)
        matches = []

        if not query_words:
            return []

        for key in self.memory.list_keys():

            key_words = tokenize(key)

            overlap = query_words & key_words

            if not overlap:
                continue

            score = len(overlap) / len(key_words)

            if query_words == key_words:
                score += 1

            value = self.memory.recall(key)

            if value is not None:

                matches.append({
                    "key": key,
                    "value": value,
                    "score": score
                })

        matches.sort(
            key=lambda item: item["score"],
            reverse=True
        )

        return matches[:limit]


    def answer_directly(self, query, *, exact_only=False):

        match = re.match(
            r"^\s*(?:what is my|what's my|"
            r"do you remember my)\s+(.+)$",
            query,
            flags=re.IGNORECASE
        )

        if not match:
            return None

        query_words = tokenize(match.group(1))
        candidates = self.retrieve(match.group(1))

        exact = [
            item for item in candidates
            if tokenize(item["key"]) == query_words
        ]

        strong = [
            item for item in candidates
            if len(tokenize(item["key"])) >= 2
            and tokenize(item["key"]) <= query_words
        ]

        if exact_only and not exact:
            return None

        matches = exact or strong

        if len(matches) == 1:

            item = matches[0]

            return (
                f"{item['key'].replace('_', ' ').capitalize()}: "
                f"{ascii(item['value'])}"
            )

        if len(matches) > 1:
            return (
                "Multiple matching memories: "
                + ", ".join(
                    item["key"] for item in matches
                )
            )

        return "I don't have a matching saved memory."


    def ask_local(self, question, local_provider):

        memories = self.retrieve(question)

        if not memories:
            return "No relevant saved memories found."

        prompt = memory_prompt(question, memories)
        if prompt is None:
            return WITHHELD
        return local_provider.generate(prompt)
