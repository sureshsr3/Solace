# Privacy filter

## Security audit

After owner login, enter `/audit` to see the newest 20 security events,
newest first. Each row has a sequence number, UTC timestamp, random run ID,
event, outcome and a fixed target label. A run ID groups one program launch.
Unknown names and events without a target display as `unknown`. An allowed
command means it passed the command check. A separate execution or write
event reports whether the operation succeeded.

The assistant and vault terminals record authentication, session locks,
permission decisions, tool execution, memory and document changes, vault
operations and privacy or evidence blocks. A block is a detector match.
It can be a false positive. Records omit prompts, passphrases, tool arguments,
filenames, memory keys, content and exception details.

The encrypted journal in `data/audit.db` retains the latest 2,000 events.
It is excluded from vault backups. Tool events now use this journal exclusively.
Any existing `assistant.log` remains on disk unchanged.
The journal uses the same Windows profile protection as the databases.
Deletion or rollback by a local user is possible. If logging fails, a warning
appears and normal access checks still apply. Operations can complete without
a record. Direct library calls outside the terminal applications are outside
this journal's scope.

## Investigating failures

After login, run `/errors` to see the latest 20 tracked exceptions in the
retained journal. Counts cover just those rows. Match the error number in a
terminal message or an owner API response's `X-Error-ID` header to the ID
column. The header applies to unexpected exceptions handled by API middleware.
Scoped clients receive no journal ID. Streaming failures keep their existing
numeric error frames.

Each row shows UTC time, run ID, source and a fixed category. The tracker
omits exception messages, class names and tracebacks. It covers terminal
commands, routing, memory confirmation, tools, API requests, speech, streams
and background work. Expected refusals and handled status responses may
appear only in `/audit`. Use `/diagnostics` to check dependencies and
`/recovery` to inspect service retries.

## Content checks

The API checks incoming chat questions, temporary chat history, task
questions, document searches and speech synthesis text for the request's
bearer token and the configured Gemini key (at least eight characters).
Matches return HTTP 422 before processing. Other tokens and arbitrary
secrets may go undetected. Temporary local chats can still contain personal
information. Saved chats apply the broader content checks before writing.
Streaming can show generated content before the final storage check.

The filter also checks normalized field names in structured cloud messages.
The offline system check inspects its temporary audit journal for synthetic
tokens and sample content after a rejected request and normal chat activity.

Use `/permissions` to see the current policy. General chat can reach Gemini,
including prior turns and tool results. Use `/local` for local generation.
The filter checks outbound Gemini message content and web queries. A match
blocks the request, even if you would otherwise approve a web search.

The same checks apply to new memory writes, proposed values, document names
and extracted page text before indexing. Remove private details from a copy
and retry. A blocked update leaves any previous record intact. Existing
databases and logs are unchanged. Use `/forget key` or `/unindex filename`
to remove a record. These operations do not guarantee secure erasure.

Journal protections do not cover terminal input, shell history, other programs or services,
or logs produced separately by libraries.

Detection uses patterns for credentials, email addresses, common phone
formats, and numbers resembling payment cards or US Social Security numbers.
Ordinary IDs can trigger false positives. Names, addresses, medical details,
unusual formats, split text, images and arbitrary secrets can go undetected.
See [encrypted storage and recovery](STORAGE.md) for database protection. Keep sensitive originals outside the
workspace and avoid entering real credentials into chat.

## Retrieved instructions

The Gemini request that can select tools sees no retrieved passages or
filenames. Empty search retries receive a fixed status. A separate request
without tools receives filtered results to write the answer. Tool-based
answers leave a placeholder in conversation history, so repeat relevant
details in follow-up questions. Approved search results and workspace names
can still reach Gemini for that answer.

Local memory and document answers use the same separation of question and
evidence. Common instruction-like passages are excluded from generation.
This can omit useful material, including examples in security documentation.
Explicit lookups such as /search-docs and /recall still display source text.
Treat it as untrusted. Filtering can miss disguised instructions and generated
answers can still be wrong. The app never treats generated text as terminal
input or as approval for a search or memory write.
