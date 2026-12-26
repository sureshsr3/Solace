# Solace feature inventory

Audited against Windows candidate `0.20.5-rc1`, Git `e902433`, on 15 December 2026.
See [production handover](HANDOVER.md) for acceptance evidence, limitations and recovery.
This is an inventory of implemented features. Hardware and service coverage vary.

## Phase map and terminal commands

All 69 top-level slash commands are listed below. Subcommands are grouped under their
parent. The first two commits (`b709373` and `a061425`) cover the foundations through
Phase 5. Git does not establish separate completion milestones for Phases 1–4.

| Phase | What the owner can do | Controls and evidence |
| --- | --- | --- |
| 1–5 · Chat | Route greetings, time, workspace listings, local prompts and personal recall. General terminal questions can go to Gemini. Cloud planning can request time, file listing or confirmed web search. Inspect usage and routing. | `/local`, `usage`, `stats`, `reset`, `exit`. See `router.py`, `agent.py`, `tests/test_tools.py`. |
| 1–5 · Memory | Save and retrieve personal facts, recognize personal questions, review proposed facts before saving, search by meaning or combine keywords and embeddings with reranking and relevance cutoffs. | `/remember`, `/recall`, `/forget`, `/memories`, `/semantic`, `/hybrid`, `/ask-memory`. See `tests/test_memory_retrieval.py` and `tests/test_semantic_memory.py`. |
| 1–5 · Documents | Index local text, Markdown and text PDFs. Search passages, ask with citations, detect changed files and remove indexes. Scanned files need OCR. | `/index`, `/docs`, `/search-docs`, `/ask-docs`, `/unindex`. [Document guide](DOCUMENTS.md). |
| 6 · Protection | Inspect command policy, lock the session and review audit events. Owner enrollment, login throttling, encrypted storage, sensitive-content screening and separation of retrieved evidence from tool planning. | `/permissions`, `/lock`, `/audit`. [Owner](AUTH.md), [privacy](PRIVACY.md), [storage](STORAGE.md). |
| 7 · Workers | Submit temporary or persistent local work, schedule and reprioritize it, cancel or forget tasks, inspect load, cache and service cooldowns. Up to two workers, eight active tasks, with resource-based throttling. | `/async`, `/persist`, `/tasks`, `/result`, `/cancel`, `/forget-task`, `/schedule`, `/schedules`, `/priority`, `/cache`, `/clear-cache`, `/recovery`, `/resources`. [Task guide](TASKS.md). |
| 8 · Clients | Use local web chat, temporary context, saved owner threads, streaming and cancellation. Issue and revoke scoped grants. Pair a phone over pinned HTTPS for five minutes. | `api.py`, `mobile.py`, `phone_client.py`, `web/`. [API guide](API.md). |
| 9 · Voice | Dictate editable questions, play replies, adjust voice, rate and volume, use hands-free turns, wake phrase and interruption. Browser tab and Windows speech components required. | Microphone, Read aloud, Voice settings, hands-free and Hey Solace controls. `tests/capture.test.js`, `web_smoke.py`. |
| 10 · Windows | Discover supported apps, request launches, select app windows and approve focus, window state, text, shortcuts, pointer, OCR, inspection and control activation. | `/apps`, `/find-app`, `/open`, `/windows`, `/switch`, `/minimize`, `/maximize`, `/restore`, `/type`, `/shortcut`, `/move`, `/click`, `/ocr`, `/inspect`, `/activate`. [Desktop guide](DESKTOP.md). |
| 11 · Planning | Preview ordered plans, generate local plans, adapt pending steps, resolve window ambiguity, verify results and reuse encrypted templates. Each action remains supervised. | `/plan`, `/ai-plan`, `/workflow`. `tests/test_windows.py`. |
| 12 · Research | Approve public page retrieval, inspect static HTML, rank passages, follow approved destinations, summarize, compare cited findings and revisit saved excerpts. | `/browser`, `/research`. `tests/test_browser_control.py`. |
| 13 · Goals | Pursue window goals, select approved information tools, retain bounded session context, evaluate evidence, correct gaps and resume checkpointed local missions. | `/goal`, `/agent`, `/context`, `/mission`. `tests/test_tool_agent.py`, `tests/test_missions.py`. |
| 14 · Teams | Coordinate local analyst, reviewer and writer roles. Compare independent and parallel drafts, inspect handoffs, consensus, dissent and timings. | `/team`. `tests/test_agent_team.py`. |
| 15 · Vision | Ask about workspace images, extract text, analyze an approved window, combine OCR, visual labels and accessible controls, compare session snapshots. | `/vision`, `/screen`, `/visual`, `/understand`, `/snapshot`. `tests/test_vision.py`, `tests/test_windows.py`. |
| 16 · Assistance | Subscribe to task outcomes, set session rules, snooze reminders, save timed reminders, opt into desktop alerts and rank suggestions using feedback. | `/events`, `/rules`, `/remind`, `/suggest`. [Task guide](TASKS.md). |
| 17 · Skills | Enable bundled or custom declarative report skills, route and chain reports, deduplicate work, inspect performance, back up and restore revisions. | `/plugins`, `/skill`. [Plugin guide](PLUGINS.md). |
| 18 · Learning | Opt into foreground local style preferences, comparisons, ratings, adaptation, explicit corrections and session analytics. Review duplicate, conflicting or stale memories with owner approval. No weight training. | `/learn`, `/maintain`. [Learning guide](LEARNING.md). |
| 19 · Operations | Check readiness, validate configuration, inspect encrypted error references, rotate backups, rehearse restores, benchmark cache and search, install offline and verify the release. | `/diagnostics`, `/errors`, `configuration.py`, `vault.py`, `stress_test.py`, `install.py`. [Release guide](RELEASE.md). |
| 20 · Assurance | Test authenticated recovery, review dependencies, simulate outages, check keyboard navigation and voice, reproduce and verify the package, and transfer operating procedures. | `system_check.py`, `dependency_review.py`, `tests/test_reliability.py`, `web_smoke.py`, source-only `verify_release.py` and [handover](HANDOVER.md). |

## HTTP surface

Routes below use `/api/v1` on the laptop. The owner has all scopes. Scoped clients
need the permissions listed. A session check does not renew the owner timeout.

| Access | Method and path |
| --- | --- |
| Any valid session | `GET /session` |
| Chat, plus memory or documents for those modes | `POST /chat`, `POST /chat/stream` |
| Chat | `GET /speech/voices`, `POST /speech`, `POST /speech/wake`, `POST /speech/synthesize` |
| Time | `GET /time` |
| Memory | `GET /memories`, `GET /memories/{key}` |
| Documents | `GET /documents`, `POST /documents/search` |
| Owner | `GET /ready`, `DELETE /session`, `GET /speech/preferences`, `POST /speech/preferences` |
| Owner | `GET /conversations`, `POST /conversations`, `POST /conversations/stream`, `GET /conversations/{key}`, `DELETE /conversations/{key}` |
| Owner | `GET /tokens`, `POST /tokens`, `DELETE /tokens/{token_id}` |
| Owner | `GET /tasks`, `POST /tasks`, `GET /tasks/{job_id}`, `DELETE /tasks/{job_id}` |

Public laptop routes outside the prefix serve the UI and its assets, `/health`,
`/docs`, `/openapi.json` and Swagger assets. Terminal `/docs` lists indexed files.
The separate mobile listener exposes only `POST /api/v1/chat` and `GET /api/v1/time`
to the paired peer. Optional memory and document context can disclose personal content.
There is no mobile desktop-control interface.

## Operating boundaries

- Default request destination depends on the interface. Use explicit local commands
  for private terminal questions. Gemini and approved web searches involve external services.
- Saved jobs resume when the authenticated terminal runs. Session rules, temporary
  context, visual memory, cached replies and client grants are not durable services.
- Local readiness checks the memory vault, free disk reserve and configured model
  listing. It cannot guarantee generation quality, cloud availability or recovery.
- The release includes two bundled report definitions, `health` and `workload`.
  User-authored definitions and the active workspace must be preserved separately.
