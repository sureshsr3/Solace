"""Encrypted research snapshots. Only original cited excerpts are answer evidence."""
from datetime import datetime, timezone
import json
import re

import browser_control
from evidence import suspicious
from privacy import sensitive
from vault import DATA, database

PATH = DATA / "research.db"
USAGE = ("Use /research save <name> <edge|chrome> <2-4 URLs> -- <question>, "
         "list, show <name>, search <terms>, ask <question> or delete <name>.")


def valid_name(name):
    return bool(re.fullmatch(r"[a-z][a-z0-9_-]{0,39}", name)) and not sensitive(name)


def entries():
    if not PATH.exists():
        return {}
    with database(PATH, "research") as db:
        return {name: json.loads(raw) for name, raw in db.execute(
            "SELECT name, body FROM reports ORDER BY rowid DESC")}


def save(name, question, report):
    if (not valid_name(name) or sensitive(question) or suspicious(question)
            or sensitive(report.text) or suspicious(report.text)):
        raise ValueError
    record = {"saved": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "question": question, "report": report.text, "excerpts": report.excerpts}
    PATH.parent.mkdir(parents=True, exist_ok=True)
    with database(PATH, "research", write=True) as db:
        db.execute("CREATE TABLE IF NOT EXISTS reports (name TEXT PRIMARY KEY, body TEXT NOT NULL)")
        return db.execute("INSERT OR IGNORE INTO reports VALUES (?,?)",
                          (name, json.dumps(record))).rowcount == 1


def delete(name, record):
    with database(PATH, "research", write=True) as db:
        return db.execute("DELETE FROM reports WHERE name=? AND body=?",
                          (name, json.dumps(record))).rowcount == 1


def retrieve(records, query, ask):
    from document_rag import words

    terms = words(query)
    ranked = []
    for name, item in records.items():
        context = terms & words(name + " " + item["question"])
        for excerpt in item["excerpts"]:
            text = browser_control._clean(excerpt["text"])
            overlap = terms & words(text)
            if not text or not (context or overlap):
                continue
            score = 3 * len(overlap) + len(context)
            origin = f"{name} | {item['saved']} | original [{excerpt['ref']}] {excerpt['url']}"
            ranked.append((score, origin, text))
    passages, origins = [], []
    budget = 4800
    for _, origin, text in sorted(ranked, key=lambda row: -row[0]):
        size = len(text.encode("utf-8"))
        if size > budget:
            continue
        origins.append(origin)
        passages.append({"id": len(passages) + 1, "text": text})
        budget -= size
        if len(passages) >= 10:
            break
    missing = "No supporting excerpts found in saved research."
    if not passages:
        return missing
    if not ask:
        return "\n".join(f"{origin}\n> {p['text']}" for origin, p in zip(origins, passages))
    task = ("Answer in a complete sentence. Preserve currency symbols and measurement units "
            "exactly as given in the cited text. Question: " + query)
    return browser_control.answer_passages(task, passages, "Saved research answer", missing, origins)
