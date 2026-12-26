# Background queries

After [owner login](AUTH.md), enter one command per line. Start Ollama for
local generation. Memory queries use your saved facts and document queries
use your [existing index](DOCUMENTS.md).

```text
/async /local Explain how a solar cell works
/async /ask-memory What am I learning?
/async /search-docs launch date
/async /ask-docs When does the project launch?
/tasks
/result 1
/cancel 2
```

## Session task notices

In the signed-in `main.py` terminal, enable notices before submitting a job.

~~~text
/events on
/async /local Explain how a solar cell works
/events list
~~~

Workers report completions and failures for background queries, scheduled runs and whole missions. Solace shows up to three new notices before the next regular prompt. If you are already typing, finish the current line or press Enter. Notices wait until any memory approval is resolved. Use the displayed task ID with `/result` to read the answer. Recurring jobs reuse their ID and expose the latest result.

| Command | Effect |
| --- | --- |
| `/events on` | Receive completion and failure notices. |
| `/events failures` | Receive only failure notices. |
| `/events list` | Review up to 20 recent notices and mark them read. |
| `/events clear` | Clear history and pending notices while keeping the current mode. |
| `/events off` | Disable notices and clear history. This is the default at sign-in. |

Changing modes clears earlier notices. The event history holds only task IDs and outcomes in memory. Cancellation and paused jobs produce no notice. Forgetting a task removes its notices. Reset clears event history, and locking or exiting ends the subscription. These commands leave the underlying task queue and saved results unchanged.

## Session reminders

In the signed-in `main.py` terminal, use a delay, an absolute time with a UTC offset, a recurring interval or an active task ID from `/tasks`. Replace the example IDs with yours.

~~~text
/remind in 10m Review the draft
/remind at 2030-01-01T09:00-05:00 Review the agenda
/remind every 1h Stretch
/remind after p2 Review the task outcome
/remind list
/remind snooze 1 5m
/remind done 1
/remind clear
~~~

Reminder text appears at the **next regular prompt** after it becomes due. Press Enter if the terminal is waiting for input. Delivery waits for pending approvals and active foreground work. Locking, leaving the session or resetting the conversation clears session reminders. Use another alarm for time-critical deadlines.

The task form fires once on completion, failure or cancellation, including the next run of a recurring job. It works independently of `/events`. Only the task ID, outcome and your reminder text appear. A pending task reminder can be snoozed after the task finishes.

Use `s`, `m`, `h` or `d` for delays up to 365 days. Recurring intervals start at one minute. Missed repeats produce one notice. Snoozing sets the next deadline relative to now and shifts future repeats. Times display in UTC.

Keep text to 240 printable characters. Avoid private details, which can remain in terminal scrollback. Reminder text stays in session memory and is never executed. The limit of 20 includes delivered reminders so you can snooze them. Use `done` to remove one reminder or stop a recurring reminder. Clearing reminders leaves tasks and rules unchanged.

## Saved reminders and Windows alerts

Use `save` to keep a timed reminder in the encrypted task database across reset, lock and restart. Use the returned ID beginning with `s` to snooze or remove it.

~~~text
/remind desktop on
/remind save in 10m Review the draft
/remind save every 2h Take a break
/remind list
/remind snooze s1 5m
/remind done s1
/remind desktop off
~~~

Saved reminders accept `in`, `at` and `every`. Task-triggered reminders stay session-only. You can keep up to 20 saved reminders in addition to 20 session reminders. The list includes both. Use `/remind done <ID>` for individual saved entries, including delivered reminders. The `/remind clear` command clears only session reminders.

Windows alerts start disabled at each sign-in. Turning them on covers both kinds of reminders. The generic banner contains no reminder text. Simultaneous alerts share a banner, and Windows settings may suppress it. The terminal still shows the details. Solace must be running and signed in to send alerts. Saved reminders that become due while signed out appear at the next regular prompt after sign-in. Missed repeats are combined.

## Proactive suggestions

Use `/suggest list` in the signed-in terminal for a one-time review. Automatic suggestions start off. For example, if a scheduled job is waiting and task notices are off, Solace may recommend enabling failure notices. You decide whether to run the command.

~~~text
/suggest list
/suggest on
/suggest dismiss schedules
/suggest restore
/suggest off
~~~

Solace checks local task statuses, worker availability, reminder counts and notification settings at regular prompts. It uses fixed rules and sends no content to a model. Suggestions never run commands or change notification settings.

At most one automatic suggestion appears per prompt. By default, resource pauses and failed tasks take priority over capacity warnings and notification tips. A topic can appear again after Solace observes that the condition cleared and returned. To hide a topic, use its bracketed name without brackets. The list also respects dismissals. Restoring topics clears dismissals and lets active suggestions appear again.

### Personalizing suggestions

Use explicit feedback to rank the topics that matter to you. For example, prioritize scheduling tips and reduce the priority of session reminder capacity warnings.

~~~text
/suggest more schedules
/suggest less session
/suggest profile
/suggest list
/suggest save
~~~

Each vote moves a topic one step between −2 and +2. Higher scores appear first when several topics apply. Ties use the default priority order. A score of −2 keeps the topic in the manual list and stops automatic tips for it. Dismissal hides it from both until restored. Feedback never creates a suggestion when its condition is absent.

Use `/suggest profile` to compare current and saved scores for all seven topics. Only `/suggest save` writes your scores to the encrypted task database. It stores topic names and scores. It does not save a feedback history or enable automatic suggestions at sign-in.

Turning suggestions off, resetting the conversation, locking or exiting discards unsaved feedback and dismissals. Saved scores apply again at the next sign-in. Use `/suggest forget` to clear both current and saved scores. Use `/suggest restore` to clear dismissals and redisplay eligible tips without changing the scores. Tasks, reminders and rules have their own controls.

## Session rules

Use the signed-in main terminal to automate read-only reactions to future task outcomes. Rules start empty and work independently of `/events`. For example, request a resource report after two consecutive local failures.

~~~text
/rules add failed /local 2 resources
/rules list
/rules test failed /local
/rules remove 1
/rules clear
~~~

Use the ID returned when adding a rule. The syntax is `/rules add <outcome> <source> <count> <action>`.

| Field | Choices |
| --- | --- |
| Outcome | `completed` or `failed` |
| Source | `any`, `/local`, `/ask-memory`, `/ask-docs`, `/search-docs` or `/mission` |
| Count | 1 through 9 consecutive matching outcomes |
| Action | `notify` for a notice, `queue` for task counts or `resources` for the resource report |

Outcomes count in finish order. An opposite outcome from the selected source resets progress. Other sources, pauses and cancellations have no effect. A rule starts counting again after each trigger. Scheduled runs count separately. Missions count as a single task.

The test command previews one outcome against current progress without changing it. With the example above, it predicts a trigger only after one actual local failure. Reports reflect conditions at the next regular prompt. Repeated triggers share a report. No rule can submit a job or run an arbitrary command.

Up to eight rules can be active. Removing a rule discards its pending actions. Clearing rules, resetting the conversation, locking or exiting removes all rules and pending actions. To silence both rules and ordinary notices, use `/rules clear` and `/events off`.

## Checkpointed missions

Use the authenticated main.py terminal for a sequence of two to eight local queries. Separate steps with `->`. Review the full sequence before approving storage, background execution and resumption at the next login.

~~~text
/mission /local Explain solar panel efficiency -> /local Explain battery efficiency -> /synthesize Compare the two kinds of efficiency
/tasks
/result p1
~~~

Use the ID printed at submission. Steps can use /local, /ask-memory, /search-docs or /ask-docs. An optional final /synthesize asks local Qwen to combine filtered excerpts of earlier answers, with a shared 4,800-byte evidence budget. Other queries are independent. Check the synthesis against the step outputs. The model can make mistakes. Browser, external search, desktop actions, nested missions and schedules are excluded.

The queue holds prompts and finished results in the encrypted tasks database. The request limit is 8,000 characters and saved output is limited to 64,000 characters including formatting. Use /tasks for saved step counts and /result for available answers. The assistant must be running and signed in. On lock or exit the worker stops. At the next sign-in it validates the plan and resumes at the first step without a saved result. Interrupted computation can repeat. Retrieval can reflect changed data after a restart.

An ordinary step failure stops the mission. Use /result to inspect earlier checkpoints. Cancellation with /cancel p1 permanently stops the mission and discards its saved answers. Remove a finished or cancelled record with /forget-task p1. Clearing agent working memory does not erase saved missions.

## Saved jobs

Use `/persist` instead of `/async` to keep a job across restarts. The same
four local commands are supported. For example, try the following after login.

```text
/persist /local Explain the phases of the moon
/tasks
/result p1
```

Use the actual ID printed when submitting. Saved IDs start with `p`.
Locking or exiting stops the current attempt. The next authenticated session
automatically restarts unfinished single queries from the beginning, after rechecking
the command and route policy. No worker runs as a Windows service. A crash
before the answer is saved can repeat computation. Retrieved information can
change between attempts. Completed, cancelled and failed jobs do not restart.

Use `/cancel p1` to permanently stop an unfinished job. Use `/forget-task p1`
to remove a finished or cancelled entry. Saved answers are separate copies.
Forgetting a memory or removing a document does not remove earlier answers.
At 20 saved entries you must remove one before saving another.

The pending question is stored in encrypted `data/tasks.db`. On completion
the answer replaces the question. Failed and cancelled entries retain status
without the question. The privacy filter checks questions and answers before
storage. Limits are 8,000 characters per question and 64,000 per answer.
The queue is excluded from vault backups. Only one session can own it at a
time. If another session owns it or the queue cannot be opened, ordinary
`/async` work remains available. Close the other session and sign in again.

## Priorities and schedules

Use these commands inside the authenticated assistant. Replace example IDs
with your own. Only the four local query commands above can be scheduled.

```text
/async low /local Explain how eclipses happen
/persist high /ask-memory What am I learning?
/schedule in 30s high /local What is 12 plus 9?
/schedule at 2030-01-01T09:00-05:00 /ask-docs When is launch day?
/schedule every 1h low /search-docs release notes
/schedules
/priority p3 high
/result p3
/cancel p3
/forget-task p3
```

All schedules use encrypted storage. For a relative delay or interval,
use an integer with s, m, h or d. The maximum is 365 days. Recurrences
start after one interval and require at least 60 seconds. For a specific
instant include the UTC offset or Z. Deadlines display in UTC. Intervals
use elapsed time, so a day means 24 hours even across daylight saving changes.

Ready jobs run in high, normal (default), then low priority order. Ties
use submission order. Changing priority affects only waiting jobs. A
running job keeps its worker. Scheduled jobs reserve one of the eight
queue slots but use no worker until due.

The five-minute idle lock still applies. When signed out or closed, no jobs
start. An overdue schedule runs once after login. Repeated jobs never overlap
themselves and skip missed intervals to stay on their original cadence.
Each recurrence retains its question and replaces the prior answer. Use
/result to read the latest completed answer while the schedule is active.
A failed run stops the schedule. Cancellation clears the question and answer.
Use /forget-task to remove the remaining record.

## Session cache

Use `/cache` to see entry counts, encoded bytes, evictions, hits and misses.
`/clear-cache` removes cached results and leaves session counters intact.
It does not delete task results, saved facts, indexed documents or chat history.
Use `reset` to clear conversation history and cached results together.

Foreground and background queries share an in-memory cache during one login.
Identical simultaneous requests can share one model call. Local answers expire
after five minutes, embedding batches after 30 minutes and Gemini summaries
after two minutes. A summary requires the same question and fresh matching
evidence. General Gemini chat, planning, permissions, tools and web requests
always run normally. Scheduled jobs bypass answer caching but can reuse
embeddings. Detected sensitive content, failed calls, empty answers and
questions matching freshness keywords bypass answer storage.

The cache holds up to 128 entries and 8 MiB of serialized results. Least
recently used entries are evicted first. Expired entries are removed on
access. Lock, logout, successful memory changes and document index updates
clear cached results. Replacing a model under the same name or asking for
a fresh answer without using a recognized keyword can reuse an earlier
result. Use `/clear-cache` before repeating such requests.

## Offline performance checks

Run `python stress_test.py` from the project virtual environment. It uses
synthetic inputs and a temporary encrypted document index. No model server
or owner login is required.

Eight threads each read 2,000 small cached embedding results. The script
reports the median throughput of three warm runs at the default 128 entries
and at a test capacity of 1,024. It checks every returned value and fails on
a miss. These timings measure cache lookup and decoding only. Request
preparation, inference and network latency are outside the benchmark.

The document trial matches 10,000 synthetic passages across 40 files and
checks the first three results for stable ordering. It measures peak Python
allocations during search with tracemalloc. Native SQLite allocations and
total process memory are outside that measurement. Search still reads and
checks each indexed file. Ranking keeps only three leading candidates.

Compare runs on the same machine with similar background load. Run
`python -m unittest discover -s tests -p test_scaling.py` to check concurrent
writes, invalidation, eviction, mixed expiration times and ranking without
relying on hardware-specific throughput targets.

## Task controls

Results appear only when requested.
Asking early returns the current status. Background activity is recorded in
/audit by command and outcome. The foreground routing counters in stats
exclude background queries.

Two workers share eight active, queued or scheduled slots. A busy model may serialize
requests. At 20 session-only entries, a new /async submission evicts the
oldest finished session-only task.
Cancelled jobs discard late answers and attempt to interrupt local network
requests. A worker can take time to stop while reading or connecting.

Ordinary /async results stay in session memory. Locking, idle expiration or
exiting clears those tasks and cancels their work. Previously printed terminal text
remains visible. A result can reflect earlier data even after a memory or
document changes. Use /lock to clear the session. Cloud calls, tool approvals,
index updates and memory writes remain foreground operations.

## Resource monitoring

Run `/resources` after login. Install the optional system counters on a
new checkout with `python -m pip install -r requirements-monitor.txt`
in the assistant's virtual environment.

The assistant samples system CPU and RAM every two seconds. Available RAM
and the assistant's resident memory are in MiB. The sampled peak covers
this login. The assistant figure excludes the separate Ollama process.
System usage includes Ollama and other applications.

The higher of system CPU and RAM usage controls new background starts.

| Measured usage | Worker limit |
| --- | --- |
| Below 85% under normal load | 2 |
| 85% or higher | 1 |
| 95% or higher | 0 |
| Counters unavailable | 1 |

After a pause, starts resume below 90%. Full capacity returns below 80%.
The gap prevents repeated changes at a threshold. Ready jobs automatically
resume in priority order. Running jobs and foreground commands continue.
These limits control concurrency and cannot guarantee a fixed memory or
CPU ceiling. The five-minute idle lock still applies.

The report shows queue depth, task outcomes, time waiting after a task
becomes ready, and time spent running. Each service shows average, latest
and longest call duration, including retries and cooldown rejections.
Cache hits skip the service and do not add latency samples. Use `/cache`
to inspect hits and `/recovery` for retry counts.

Counters are held in memory for one login. The security journal records
capacity changes without numeric samples or task content.

## Retry and failure recovery

Run /recovery to see the local model, embedding, Gemini and web search
circuits. Each line shows the service state, extra attempts and recoveries
since this process started. A recovery is a successful call after a retry or
a successful probe. Counters and service cooldowns reset on process restart.
The encrypted /audit journal records retries and circuit transitions.

Temporary connection failures, timeouts and HTTP 408, 429, 500, 502, 503
and 504 responses can trigger up to two retries. The initial backoff is
about half a second and doubles with randomized jitter. The application
starts retries only within 30 seconds of the first attempt. An in-progress
request can take longer. Gemini calls may incur additional usage if the
service processed an earlier request before the connection failed. The usage
command counts actual attempts and only counts tokens reported by the service.

After three consecutive temporary failures, that service pauses for 30
seconds. The next eligible request tests the service while concurrent requests
are held back with an error. A failed probe starts another cooldown. A
Retry-After delay over five seconds pauses the service instead of waiting
in the terminal. A Gemini quota response without a retry time pauses Gemini
immediately. There is no automatic switch from local processing to Gemini.

An approved web query makes at most one application-level attempt per
configured engine. Empty results can lead to a new query with a new approval.
Denials, privacy blocks and invalid inputs are never retried. The retry policy
does not replay entire conversations, writes or tool executions. Background
cancellation interrupts retry waits. Existing keyword and excerpt fallbacks
remain available.

A saved job running when the process unexpectedly stops can restart after
login. Three abrupt interruptions of the same run stop automatic recovery.
A successful recurring run resets this count. Clean locks and exits pause
jobs without consuming an interruption. If a service call exhausts its retry
budget and no fallback succeeds, the job fails. Check /result and /recovery,
then submit a new job if needed.

## Validate failure recovery

Run `python -m unittest discover -s tests -p test_reliability.py -v` with
the project environment active. The suite uses a temporary owner, encrypted
stores and loopback HTTP services. It advances a test clock and skips retry
delays. It simulates a job left in the running state and a failed file
replacement without stopping your processes or filling the drive.

Local chat expects a final completion marker. If the model stream ends
before any text arrives, or a non-streaming reply lacks confirmation,
the normal retry budget applies. Once text has been emitted, an interrupted
stream counts as a service failure and the partial turn is discarded.
An interrupted recovery probe restarts the cooldown. A new request after
the cooldown tests availability. Failed writes require a separate retry.
