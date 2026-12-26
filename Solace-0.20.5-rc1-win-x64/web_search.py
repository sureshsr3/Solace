from ddgs import DDGS
from recovery import SERVICES
from urllib.parse import urlsplit
from privacy import check

MAX_RESULTS = 5

BACKENDS = [
    "yahoo",
    "brave",
    "duckduckgo"
]


def clean_text(value, limit):
    return "".join(
        char for char in str(value)
        if char.isprintable()
    )[:limit]


def web_search(query):

    check(query)
    engines = iter(BACKENDS)

    def attempt():
        # Each approved engine is tried at most once for this exact query.
        for backend in engines:
            print(f"[Trying search engine: {backend}]")

            results = DDGS(timeout=10).text(
                query,
                region="us-en",
                safesearch="moderate",
                max_results=MAX_RESULTS,
                backend=backend
            )

            sources = clean_sources(results)
            if sources:
                print(f"[Search successful: {backend}]")
                return sources
        return []

    return SERVICES["search"].call(attempt)


def clean_sources(results):
    sources = []

    for result in results[:MAX_RESULTS]:

        url = str(result.get("href", ""))

        if not url.isprintable():
            continue

        try:
            parsed = urlsplit(url)

            if parsed.scheme not in ("https", "http"):
                continue

            if not parsed.hostname:
                continue

        except ValueError:
            continue

        sources.append({
            "title": clean_text(
                result.get("title", ""), 200
            ),
            "url": url,
            "snippet": clean_text(
                result.get("body", ""), 1500
            )
        })

    return sources
