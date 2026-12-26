"""One approved HTTPS document, inspected in an offline disposable browser."""
import http.client
import hashlib
from dataclasses import dataclass
import ipaddress
import json
import re
import socket
import ssl
from collections import Counter
from urllib.parse import urlsplit, urljoin

from privacy import sensitive
from evidence import suspicious

LIMIT = 2 * 1024 * 1024
RESEARCH_USAGE = "Use /browser research <edge|chrome> <2 to 4 public HTTPS URLs> -- <question>."
USAGE = ("Use /browser <inspect|read|summarize|ask|links|follow> <edge|chrome> <public HTTPS URL> "
         "[question or link selector].\n" + RESEARCH_USAGE)


def parse_research(argument):
    sources, separator, question = argument.partition(" -- ")
    fields = sources.split()
    question = question.strip()
    if (not separator or not argument.isprintable() or not 4 <= len(fields) <= 6
            or fields[0] != "research" or fields[1] not in {"edge", "chrome"}
            or not 1 <= len(question) <= 400 or sensitive(question) or suspicious(question)):
        raise ValueError
    pages = [_public_url(url) for url in fields[2:]]
    if len({(p.hostname, p.path or "/") for p in pages}) != len(pages):
        raise ValueError
    return fields[1], pages, question


def parse(argument):
    fields = argument.split(maxsplit=3)
    if (len(fields) < 3 or fields[0] not in {"inspect", "read", "summarize", "ask", "links", "follow"}
            or fields[1] not in {"edge", "chrome"}
            or (fields[0] in {"ask", "follow"} and len(fields) != 4)
            or (len(fields) == 4 and fields[0] not in {"ask", "links", "follow"})
            or (len(fields) == 4 and (len(fields[3]) > 400 or suspicious(fields[3])))
            or not argument.isprintable() or sensitive(argument)):
        raise ValueError
    return fields[1], _public_url(fields[2])


def _public_url(url):
    if (len(url) > 2048 or sensitive(url)
            or not re.fullmatch(r"https://[A-Za-z0-9.-]+(?:/[A-Za-z0-9_./~-]*)?", url)):
        raise ValueError
    parts = urlsplit(url)
    labels = parts.hostname.split(".")
    if (len(parts.hostname) > 253 or len(labels) < 2 or not labels[-1].isalpha()
            or labels[-1] in {"localhost", "local", "internal", "home", "lan", "onion"}
            or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                   or label.startswith("xn--") for label in labels)
            or any(p in {".", ".."} for p in parts.path.split("/"))):
        raise ValueError
    return parts


class _PublicHTTPS(http.client.HTTPSConnection):
    def connect(self):
        # Connect to the validated address once. TLS still authenticates the hostname.
        answers = socket.getaddrinfo(self.host + ".", 443, type=socket.SOCK_STREAM)
        for _, _, _, _, address in answers:
            ip = ipaddress.ip_address(address[0])
            if not ip.is_global or ip.is_multicast or ip.is_reserved or getattr(ip, "ipv4_mapped", None):
                raise ValueError
        family, kind, protocol, _, address = answers[0]
        with socket.socket(family, kind, protocol) as raw:
            raw.settimeout(self.timeout)
            raw.connect(address)
            self.sock = ssl.create_default_context().wrap_socket(raw, server_hostname=self.host)


def fetch(parts):
    connection = _PublicHTTPS(parts.hostname, timeout=10)
    try:
        connection.request("GET", parts.path or "/", headers={"Accept": "text/html", "Connection": "close"})
        response = connection.getresponse()
        if (response.status != 200 or response.headers.get_content_type() != "text/html"
                or response.headers.get_content_disposition() == "attachment"
                or response.headers.get("Content-Encoding", "identity").lower() != "identity"):
            raise ValueError
        body = response.read(LIMIT + 1)
        if len(body) > LIMIT:
            raise ValueError
        return body
    finally:
        connection.close()


# Fixed automation code only. Never interpolate document strings into executable code.
_READ = r"""() => {
    if (document.body.matches('[hidden],[inert],[aria-hidden="true" i]'))
        return {rows:[],limited:false};
    const body = document.body.cloneNode(true);
    const omit = 'script,style,template,noscript,iframe,object,embed,svg,canvas,nav,aside,footer,' +
        'form,button,input,textarea,select,dialog,[hidden],[inert],[aria-hidden="true" i],' +
        '[role=navigation],[role=banner],[role=contentinfo],[role=complementary],[contenteditable]';
    body.querySelectorAll(omit).forEach(el => el.remove());
    body.querySelectorAll('[style]').forEach(el => {
        if (el.style.display === 'none' || ['hidden','collapse'].includes(el.style.visibility)
            || el.style.opacity === '0') el.remove();
    });
    const main = body.querySelector('main,[role=main]') || body;
    const articles = main.querySelectorAll('article');
    const root = articles.length === 1 && articles[0].textContent.trim().length >=
        main.textContent.trim().length * 0.5 ? articles[0] : main;
    const rows = [];
    let size = 0, text = '', kind = 'text', limited = false;
    const flush = () => {
        const line = text.replace(/\s+/g,' ').trim();
        if (line) {
            const room = 32000 - size;
            if (rows.length < 200 && room > 0) rows.push([kind,line.slice(0,room)]);
            if (line.length > room || rows.length > 199) limited = true;
            size += line.length;
        }
        text = '';
    };
    const block = 'h1,h2,h3,h4,h5,h6,p,li,tr,div,section,article,blockquote,pre,br,dt,dd,figcaption';
    const stack = [[root,false]];
    while (stack.length && !limited) {
        const [el,exit] = stack.pop();
        if (el.nodeType === 3) { text += el.data; continue; }
        if (el.nodeType !== 1) continue;
        if (el.matches(block)) {
            flush();
            kind = exit ? 'text' : el.localName;
        }
        if (exit) continue;
        if (el.matches('th,td') && text.trim()) text += ' | ';
        stack.push([el,true]);
        for (let n=el.lastChild; n; n=n.previousSibling) stack.push([n,false]);
    }
    flush();
    return {rows,limited};
}"""


def _clean(value):
    text = "".join(c for c in " ".join(value.split()) if c.isprintable())
    return "" if not text or sensitive(text) or suspicious(text) else text


def _reading(title, snapshot):
    title = _clean(title) or "[title unavailable]"
    lines = [f"Untrusted webpage | {title[:160]}"]
    seen = set()
    blocks = []
    limited = snapshot["limited"]
    for kind, raw in snapshot["rows"]:
        text = _clean(raw)
        if not text or text in seen:
            continue
        seen.add(text)
        if len(text) > 1200:
            text = text[:1200] + "…"
            limited = True
        prefix = "# " if kind in {"h1", "h2", "h3", "h4", "h5", "h6"} else "- " if kind == "li" else ""
        blocks.append((kind, text, prefix))
    if not blocks:
        return lines[0] + "\nNo usable static content found."
    # Rank short source passages by shared vocabulary and overlap with headings.
    def words(text):
        return set(re.findall(r"\b\w{4,}\b", text.casefold())) - {
            "that", "this", "with", "from", "have", "your", "will", "their", "they", "which"}

    topics = words(title)
    passages = {}
    frequency = Counter()
    for i, (kind, text, prefix) in enumerate(blocks):
        if prefix == "# ":
            topics.update(words(text))
        elif kind != "tr" and 50 <= len(text) <= 400:
            tokens = words(text)
            if tokens:
                passages[i] = tokens
                frequency.update(tokens)
    if len(passages) >= 4:
        def score(i):
            tokens = passages[i]
            return sum(frequency[t] - 1 + 3 * (t in topics) for t in tokens) / len(tokens) ** 0.5
        picks = sorted(passages, key=score, reverse=True)[:2]
        lines.append("Selected passages")
        lines.extend("> " + blocks[i][1] for i in sorted(picks))
    lines.append("Page text")
    remaining = 6000
    for _, text, prefix in blocks:
        line = "> " + prefix + text
        if len(line) + 1 > remaining:
            limited = True
            break
        lines.append(line)
        remaining -= len(line) + 1
    if limited:
        lines.append("[Page text shortened]")
    return "\n".join(lines)


def _passages(title, snapshot, question, *, budget=4800, maximum=14):
    # Prefer matching blocks for questions and retain document order for citations.
    def terms(text):
        return set(re.findall(r"\w+", text.casefold())) - {
            "the", "what", "when", "where", "how", "does", "is", "and", "are", "a", "of", "in", "to"}

    query = terms(question or _clean(title))
    candidates = {}
    for kind, raw in [("title", title), *snapshot["rows"]]:
        text = _clean(raw)
        if text:
            for start in range(0, len(text), 500):
                chunk = text[start:start + 500].strip()
                if chunk:
                    weight = len(query & terms(chunk))
                    if not question and kind in {"h1", "h2", "title"}:
                        weight += 0.5
                    candidates[chunk] = weight
    selected = set()
    for text in sorted(candidates, key=candidates.get, reverse=True):
        cost = len(text.encode("utf-8"))
        if cost <= budget:
            selected.add(text)
            budget -= cost
        if len(selected) == maximum:
            break
    ordered = [text for text in candidates if text in selected]
    return [{"id": i, "text": text} for i, text in enumerate(ordered, 1)]


@dataclass(frozen=True)
class ResearchReport:
    text: str
    excerpts: list


def synthesize(pages, snapshots, question, *, structured=False):
    from local_provider import LocalProvider

    passages = []
    missing = "Insufficient cited evidence from distinct pages. Try /browser read on each source."
    for number, snapshot in enumerate(snapshots, 1):
        selected = _passages(snapshot["title"], snapshot, question,
                             budget=4800 // len(pages), maximum=16 // len(pages))
        if not any(p["text"] != _clean(snapshot["title"]) for p in selected):
            return f"Page {number} has no usable body text. {missing}"
        for item in selected:
            passages.append({"id": len(passages) + 1, "page": number, "text": item["text"]})
    raw = LocalProvider().compare_pages(question, passages)
    if not isinstance(raw, str) or len(raw) > 12000:
        raise ValueError
    findings = json.loads(raw)
    if not isinstance(findings, list) or len(findings) > 5:
        raise ValueError
    lines = ["Local AI synthesis from selected passages"]
    cited = set()
    for finding in findings:
        if not isinstance(finding, dict) or set(finding) != {"finding", "sources"}:
            raise ValueError
        text, ids = finding["finding"], finding["sources"]
        if (not isinstance(text, str) or not isinstance(ids, list) or not 1 <= len(ids) <= 4
                or any(type(i) is not int or not 1 <= i <= len(passages) for i in ids)):
            raise ValueError
        text = _clean(text)
        if not text or len(text) > 600:
            raise ValueError
        cited.update(ids)
        refs = " ".join(f"[{i}]" for i in dict.fromkeys(ids))
        lines.append(f"> {text} {refs}")
    used = {passages[i-1]["page"] for i in cited}
    body_sources = {p["page"] for p in passages if p["id"] in cited
                    and p["text"] != _clean(snapshots[p["page"] - 1]["title"])}
    if len(body_sources) < 2:
        return missing
    lines.append("Sources and cited excerpts (untrusted)")
    excerpts = []
    for number, page in enumerate(pages, 1):
        suffix = "" if number in used else " (not cited)"
        lines.append(f"Page {number}  {page.geturl()}{suffix}")
        for item in passages:
            if item["page"] == number and item["id"] in cited:
                lines.append(f"> [{item['id']}] {item['text']}")
                excerpts.append({"url": page.geturl(), "text": item["text"], "ref": item["id"]})
    text = "\n".join(lines)
    return ResearchReport(text, excerpts) if structured else text


def analyze(snapshot, question):
    passages = _passages(snapshot["title"], snapshot, question)
    missing = "The extracted page does not provide enough evidence."
    if not passages or all(p["text"] == _clean(snapshot["title"]) for p in passages):
        return missing
    task = question or ("Summarize only the stated main points in at most four sentences. "
                        "Omit commentary about missing information.")
    label = "Local AI answer" if question else "Local AI summary"
    return answer_passages(task, passages, label, missing)


def answer_passages(task, passages, label, missing, origins=None):
    from local_provider import LocalProvider

    raw = LocalProvider().answer_page(task, passages)
    if not isinstance(raw, str) or len(raw) > 8192:
        raise ValueError
    result = json.loads(raw)
    if not isinstance(result, dict) or set(result) != {"answer", "sources"}:
        raise ValueError
    ids, answer = result["sources"], result["answer"]
    if (not isinstance(ids, list) or len(ids) > 4 or not isinstance(answer, str)
            or any(type(i) is not int or not 1 <= i <= len(passages) for i in ids)):
        raise ValueError
    answer = _clean(answer)
    if not ids or not answer or len(answer) > 1600:
        return missing
    if label == "Team answer":
        lines = [label, f"> {answer}", "Cited team excerpts (untrusted)"]
    elif label == "Agent snapshot answer":
        lines = [label, f"> {answer}", "Cited tool excerpts (untrusted)"]
    else:
        lines = [f"{label} from selected page text", f"> {answer}", "Cited page excerpts (untrusted)"]
    for i in dict.fromkeys(ids):
        if origins:
            lines.append(origins[i-1])
        lines.append(f"> [{i}] {passages[i-1]['text']}")
    return "\n".join(lines)


_LINKS = r"""() => {
    const base = document.querySelector('base[href]');
    const rows = [];
    for (const a of document.querySelectorAll('a[href]')) {
        if (a.closest('[hidden],[inert],[aria-hidden="true" i],form,[download],[aria-disabled="true" i]'))
            continue;
        const href = a.getAttribute('href');
        const name = a.getAttribute('aria-label') || a.textContent.trim() ||
            a.querySelector('img[alt]')?.alt || a.title;
        if (href.length <= 2048 && name.length <= 400) rows.push([name, href]);
        if (rows.length >= 300) break;
    }
    return {base: base?.getAttribute('href') || '', rows};
}"""


@dataclass(frozen=True)
class Link:
    label: str
    url: str

    @property
    def code(self):
        return "@" + hashlib.sha256((self.label + "\0" + self.url).encode()).hexdigest()[:12]

    def describe(self, source):
        change = " [different host]" if urlsplit(self.url).hostname != source.hostname else ""
        return f"{self.code} {ascii(self.label[:100])}{change}\n  {self.url}"


def _resolve(base, raw):
    if (not raw or len(raw) > 2048 or not raw.isascii() or not raw.isprintable()
            or any(c in raw for c in (" ", "\\", "?", "#", "%")) or raw.startswith("///")
            or (":" in raw and not raw.startswith("https://"))):
        raise ValueError
    if raw.startswith("https://") and not urlsplit(raw).hostname:
        raise ValueError
    return _public_url(urljoin(base, raw)).geturl()


def find_links(source, snapshot, selector):
    base = source.geturl()
    if snapshot["base"]:
        base = _resolve(base, snapshot["base"])
    query = " ".join(selector.casefold().split())
    terms = set(re.findall(r"\w+", query))
    ranked = {}
    for name, href in snapshot["rows"]:
        label = _clean(name)
        if name and not label:
            continue
        try:
            url = _resolve(base, href)
        except ValueError:
            continue
        if url == source.geturl():
            continue
        link = Link(label or url, url)
        text = link.label.casefold()
        if query.startswith("@"):
            if query != link.code:
                continue
            score = 1
        elif not query or query == text:
            score = 3
        elif query in text:
            score = 2
        else:
            overlap = terms.intersection(re.findall(r"\w+", text + " " + urlsplit(url).path.casefold()))
            if not overlap:
                continue
            score = len(overlap) / len(terms)
        ranked[link] = score
    return sorted(ranked, key=ranked.get, reverse=True)


def inspect_html(executable, body, *, read=False, extract=False, links=False):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=str(executable), headless=True,
                                          chromium_sandbox=True, timeout=15000)
        try:
            context = browser.new_context(offline=True, java_script_enabled=False,
                                          accept_downloads=False, service_workers="block")
            page = context.new_page()
            page.set_default_timeout(5000)
            url = "https://snapshot.invalid/"
            def serve(route):
                if route.request.url != url or route.request.frame != page.main_frame:
                    route.abort()
                    return
                route.fulfill(body=body, content_type="text/html", headers={
                    "Content-Security-Policy": "default-src 'none'; base-uri 'none'; form-action 'none'; sandbox"
                })
            context.route("**/*", serve)
            page.goto(url, wait_until="domcontentloaded")
            if links:
                return page.evaluate(_LINKS)
            title = " ".join(page.title().split())
            if extract:
                return {"title": title[:300], **page.evaluate(_READ)}
            if read:
                return _reading(title, page.evaluate(_READ))
            label = "[private title]" if sensitive(title) else ascii(title[:120])
            counts = [page.locator(selector).count() for selector in
                      ("a[href]", "button, input[type=submit], [role=button]", "form")]
            return (f"HTTP 200 | Untrusted page title: {label}\n"
                    f"Links: {counts[0]} | Buttons: {counts[1]} | Forms: {counts[2]}")
        finally:
            browser.close()
