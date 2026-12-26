# Local REST API

Run these commands in PowerShell from the project directory using the existing assistant environment.

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-api.txt
.\.venv\Scripts\python.exe main.py --setup
.\.venv\Scripts\python.exe api.py
~~~

Skip setup if the owner already exists. Choose a unique passphrase of at least 15 characters in a private terminal. Start Ollama for model requests. The API prompts for the owner passphrase at startup and prints a fresh private token. Keep the terminal private and avoid recording its output.

## Web chat

Open http://127.0.0.1:8000/ on the laptop. Select **Connect** and paste the launch token or a client token with chat access. Never enter the owner passphrase in the browser. Decline any browser offer to save the token.

### Keyboard controls

Press Tab to reach **Connect** and Enter to open the token dialog. Escape
dismisses it. After connecting, type in the question field. Shift+Enter adds
a line and Enter sends the draft. During a typed request, focus moves to
**Stop response**. Press Enter there to cancel and edit the restored draft.
Use Tab and Shift+Tab to move among source buttons and chat controls.
Choosing **New chat** returns focus to the question field.

Choose **Local** for a plain question, **Memory** to use saved memories or **Documents** to query indexed files. The latter two require the corresponding scope. The suggestion buttons fill in an editable prompt. Enter sends a question and Shift+Enter inserts a line break. Follow-ups use up to four recent question and answer pairs from the same source, capped at 3,200 characters total. Long turns are shortened. Memory and document retrieval still search using the new question, so include the topic if a short follow-up finds no matches.

### Voice input on Windows

Connect to the laptop web chat with owner or chat access. Select the microphone next to Send and allow microphone access for the local page. Wait for **Listening**, speak in US English, then select the microphone again. Recording ends automatically after 30 seconds. Use **Discard recording** or Escape to cancel. Switching away from the tab also cancels dictation.

Review the text appended to your draft and correct any mistakes before sending. Only sending the question starts a chat request. Saving the chat also saves the submitted text. The assistant processes audio in memory without creating recording files. Discarding during transcription ignores the result, although Windows may finish processing the current clip.

This feature uses the installed Windows English (United States) desktop speech recognizer, Windows PowerShell and a browser with AudioWorklet support. It was tested in Edge. If dictation is unavailable, check Windows microphone permissions, the browser's microphone permission for the local page and the installed English (US) speech language. The separate phone listener does not provide dictation.

POST /api/v1/speech requires chat access and accepts application/octet-stream containing 0.25 to 30 seconds of raw 16 kHz mono signed 16-bit little-endian PCM. Supply Content-Length. A successful response contains a text field. Only one recognition request runs at a time. Busy requests return 429 and unrecognized speech returns 422.

### Wake phrase on Windows

Open the laptop web chat, connect, choose a source and check the save setting. Select **Listen for “Hey Solace”**, confirm and allow microphone access. When **Mic on** appears, say **Hey Solace** by itself. Pause and wait for **Listening** before asking your question. The assistant releases the microphone while Windows checks each short clip. A miss resumes waiting. A match switches to hands-free conversation. The wake phrase itself is discarded.

Wake detection is off by default. It works only in the visible, connected tab. The five-minute limit includes waiting and conversation time. Wake checks do not reset the owner idle timeout. Use **Stop listening**, **End hands-free** or Escape to stop. Hiding the tab or disconnecting ends the session. Start the listener again manually for a new session.

Short bursts of nearby sound are checked locally using the Windows US English recognizer. The assistant keeps the audio in memory and returns only a match decision. It does not send these clips to the chat model or save them to history. The phrase can be missed or triggered by someone else or a similar sound. After activation, nearby speech can automatically become a question and replies play aloud. Use the feature in a private space.

POST /api/v1/speech/wake requires chat access and accepts the same PCM format as dictation, limited to 0.25–4 seconds. The result is a JSON boolean field named matched. This endpoint cannot sign in, grant permissions or open the microphone. The phone listener does not expose it.

### Hands-free conversation

Connect in the laptop web interface, choose a source and decide whether to save the chat. Send or clear any draft, then select **Start hands-free** and confirm. The regular microphone button still creates an editable draft. Hands-free mode sends recognized speech automatically, including nearby voices, and reads completed answers aloud even if automatic reading is off. Use a quiet, private space.

Wait for **Listening** before speaking. Pause for about 1.25 seconds to finish a question. The browser releases the microphone before transcription, waits for the answer and plays it aloud. By default, the microphone reopens after playback ends. Follow-ups use the same chat context as typed questions. Saved chats include automatically submitted questions and completed answers.

Select **End hands-free** or press Escape at any time. While listening, you can also say “Stop listening” as a standalone phrase and pause. This depends on correct transcription. Switching tabs, disconnecting or encountering a speech or chat error ends the mode. Ending a session does not undo a completed turn.

#### Interrupting a spoken answer

Use **Interrupt** during a hands-free reply to stop playback and ask another question. Wait for **Listening** to appear. The completed answer stays in the conversation even if you hear only part of it.

To interrupt by speaking, connect headphones and select **Allow voice interruption** before starting hands-free mode or arming the wake phrase. The confirmation describes the microphone behavior. When the page says **Speaking · Mic on · Speak to interrupt**, start your next question. Sustained sound for about 0.2 seconds stops playback. A short rolling buffer preserves the start of the question. Pause as usual to send it.

The detector uses sound level. It cannot identify the speaker. The browser requests echo cancellation, but nearby voices, speaker audio or sustained noise can trigger an interruption and be submitted as a question. Use the button with voice interruption off in noisy or shared spaces. Disconnecting resets the option. It applies to hands-free playback only, after the text response has finished generating.

The session runs for up to five minutes. Each recording ends the session without submission if the browser detects no sustained sound for 12 seconds or reaches 30 seconds without a sufficient pause. Detection is based on audio level. Background noise can trigger a turn, and very quiet speech may be missed. The separate phone client does not support this mode.

Run `node --test tests/capture.test.js` to check pause detection and recording limits. The optional Edge smoke test exercises the conversation loop with synthetic microphone input, a simulated model and muted playback.

### Spoken replies on Windows

Select **Read aloud** below any completed reply, including one reopened from History. To hear future replies automatically, enable **Read new replies aloud**. This is off by default and resets on disconnect. It applies to every source, including private memory and document answers. Consider who can hear your speakers.

Speech starts after the full answer arrives. Use **Stop playback** or Escape to stop. Starting dictation, sending another question, starting a new chat, hiding the tab or disconnecting also stops playback. If your browser blocks automatic playback, select **Read aloud** manually.

The laptop uses Windows System.Speech. The assistant creates no audio files. Longer answers are synthesized in successive sections. Dictation and synthesis share one worker slot. A stopped request can briefly keep that slot occupied.

### Voice personalization

Connect and select **Voice settings** in the footer before starting hands-free mode. Choose an enabled Windows desktop voice, one of five reading speeds and a reply volume from 0 to 100 percent. Volume affects Solace audio only. Select **Preview** to hear a sample. **Cancel** discards changes. To return to the Windows default voice, normal speed and full app volume, select **Reset to defaults** and save.

**Save settings** stores the owner's choices in the encrypted file `data/voice.settings` and restores them on the next owner login. With a client token, **Apply for session** changes only the current tab until disconnect. These settings apply to manual, automatic and hands-free replies. Recording and automatic playback permissions are separate. Restart the server after installing or removing a desktop voice to refresh the voice list.

GET /api/v1/speech/voices lists enabled names. POST /api/v1/speech/synthesize accepts JSON such as `{"text":"Good morning.","rate":0,"voice":""}`. Supply 1–1,200 characters of plain text, an optional integer rate from -2 to 2 and an optional installed voice name. An empty name selects the Windows default. The response is audio/wav and the browser sets playback volume. A busy worker returns 429 and synthesis failures return 503. Both routes require chat access.

Owner-only GET and POST /api/v1/speech/preferences read and replace the settings. The default object is `{"voice":"","rate":0,"volume":100}`. The separate phone listener does not expose the speech routes.

### Streaming answers

The web chat displays the reply as Ollama generates it. Select the square **Stop response** button to interrupt generation and return the question to the editor. Cached replies and retrieval notices can appear all at once. Document citations arrive at the end.

Only completed exchanges enter follow-up context. Saved chats check the full reply for sensitive data before writing it. Text may already be visible while that check is pending. If the connection drops during the final save, reopen History before retrying to see whether the completed exchange was committed.

POST /api/v1/chat/stream and owner-only POST /api/v1/conversations/stream accept the same JSON and credentials as their non-streaming counterparts. The original endpoints and the separate phone client still return complete replies. After a successful HTTP status, read application/x-ndjson as UTF-8, buffering across network chunks and parsing one JSON object per newline.

~~~json
{"delta":"Hello"}
{"delta":" there!"}
{"done":true}
~~~

Concatenate delta values in order. For a saved chat, the done record also contains id and revision. An error record such as {"error":409} or a closed connection without done means the client must discard the partial response. Errors before streaming use regular HTTP status codes. Close the request to cancel generation.

### Saving and resuming a conversation

Chats start temporary. To keep one, connect with the owner token and check **Save chat on this laptop** before the first message. Each successful exchange is then saved automatically. Choose **History** to reopen a conversation after reconnecting, or **Delete** to remove it from the active database. Existing backups may still contain it. **New chat** starts a separate temporary conversation. Client tokens can use temporary context only.

The encrypted file data/conversations.db uses the existing Windows vault and belongs to the same Windows profile. The vault verify, backup and restore commands include it. The privacy filter checks both question and answer before saving and can reject an exchange. Avoid entering secrets even in temporary chats. Saving a conversation does not add entries to long-term memory.

For API clients, POST /api/v1/chat optionally accepts history as an array of up to four objects containing question and answer strings (answer limit 1,600 characters). Supply only prior turns from the selected mode. The server does not persist this array.

Owner-only POST /api/v1/conversations accepts question and mode. For a new conversation omit id and revision. To continue, include the returned id and revision with the next question. A 409 indicates another tab changed the conversation. Reload it before retrying. GET /api/v1/conversations lists titles and revisions, GET /api/v1/conversations/{id} returns the ordered turns and DELETE /api/v1/conversations/{id} removes the conversation.

**New chat** removes the transcript from this page. **Disconnect** also forgets the token in this tab. Neither operation revokes the token or deletes saved data. The interface keeps chat and credentials in page memory and loads its assets locally. It checks GET /api/v1/session every ten seconds while connected and when the tab becomes visible. These checks leave the idle timer unchanged. A failed session check clears the transcript. The phone listener remains separate and does not serve this page.

For the optional browser smoke test, install Playwright in the development environment and run `python web_smoke.py` with Microsoft Edge installed. It starts a temporary loopback server with a simulated model.

## Interactive API documentation

Open http://127.0.0.1:8000/docs and select **Authorize**. Paste only the launch token. Try **GET /api/v1/time** first. For **POST /api/v1/chat**, choose **Try it out**, enter the following JSON and select **Execute**.

~~~json
{"question":"Explain how a solar eclipse happens.","mode":"local"}
~~~

## Routes

Health at GET /health reports server availability even when locked. The schema at /openapi.json and the offline docs and their assets are public on loopback. All routes below use the /api/v1 prefix and require an Authorization header of the form **Bearer TOKEN**.

| Method | Path | Purpose |
| --- | --- | --- |
| POST | /chat | Ask a question using local, memory or documents mode. Defaults to local. |
| GET | /time | Read the assistant's current time. |
| GET | /memories | List memory keys. |
| GET | /memories/{key} | Read one stored value. |
| GET | /documents | List indexed document names. |
| POST | /documents/search | Return scored passages with filenames and locations. Send only the question field. |
| POST | /tasks | Queue the same body as chat. Follow the Location header in the 202 response. |
| GET | /tasks | List session job IDs and states. |
| GET | /tasks/{job_id} | Poll for status and the completed answer. |
| DELETE | /tasks/{job_id} | Request cancellation and forget the job. |
| DELETE | /session | Lock the API and discard session jobs and cache. |

Send JSON with Content-Length up to 64 KiB and a nonblank question of at most 8,000 characters. Invalid input returns 422, oversized bodies return 413 and missing or expired credentials return 401.

## Session boundaries

The server listens only on 127.0.0.1:8000. Keep it off reverse proxies and tunnels. Any process with the token on this computer can read private data. The API locks after five minutes without authenticated requests or when the owner passphrase changes. Only requests authenticated with the launch token reset the idle timer. Close the docs tab to clear displayed answers. Stop the server with Ctrl+C and run api.py again to sign back in.

API jobs last only for this session. Use the terminal for persistent scheduling, edits, imports, cloud calls and web approvals.

## Delegating access to a local client

Keep the launch token private. It grants full API access. Use it in Swagger Authorize to call POST /api/v1/tokens with the smallest set of permissions the client needs.

~~~json
{"scopes":["chat","time"],"ttl_seconds":120}
~~~

The 201 response contains an ID and a client token. Give the local client only the token, using the same Bearer header as above. The server stores only its digest and cannot show the token again. Avoid logging the response or putting credentials in URLs. Clear the Swagger response after copying it.

| Scope | Access |
| --- | --- |
| time | GET /time |
| chat | POST /chat in local mode |
| memory | List and read all memories. Combine with chat for memory mode. |
| documents | List and search all indexed documents. Combine with chat for documents mode. |

Only the owner can use /tasks, /session and /tokens, even if a client has all four scopes. The owner can list active grants with GET /api/v1/tokens and revoke one with DELETE /api/v1/tokens/{token_id} using its ID. Revocation blocks subsequent requests and withholds pending responses checked after revocation. It does not stop a model computation already in progress.

Up to 16 client tokens can be active per session. Lifetime defaults to 120 seconds and can range from 1 to 300 seconds. Client requests never extend either deadline. Locking the session, changing the owner passphrase or stopping the server invalidates every grant. A missing, expired or revoked token returns 401. A valid token without the required permissions returns 403.

## Optional phone connection

The regular api.py server stays on loopback. Run mobile.py separately for one five-minute HTTPS session on a trusted private Wi-Fi network. This mode requires a Python 3 terminal on the phone with hidden input support. No browser, cloud relay or account on a third-party service is involved.

1. Copy only phone_client.py to the phone using a trusted transfer method such as USB. Use a terminal with Python 3.10 or newer. Keep the vault, owner passphrase and launch token on the laptop.
2. Connect both devices to the same trusted private network. On the laptop run ipconfig and find the Wi-Fi adapter's IPv4 address. On the phone check the connected Wi-Fi network's IP details. Use the current addresses in place of the examples below.
3. In the project directory start Ollama for chat, then run the following in PowerShell. The normal owner setup must already be complete.

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-api.txt
.\.venv\Scripts\python.exe mobile.py --host 192.168.1.20 --peer 192.168.1.31
~~~

4. Enter the owner passphrase on the laptop. Run the following on the phone from the directory containing the client.

~~~sh
python3 phone_client.py
~~~

5. Scan the laptop QR with an offline text scanner and paste the complete text at the hidden prompt. Alternatively transfer the printed code privately. Treat it as a password. Avoid cloud clipboard sync, web scanners, screenshots and shell arguments. Clear the clipboard and scanner history. Use /time to check connectivity, then type a question.
6. Type /quit to close the phone client. Press Ctrl+C on the laptop to end access early. Closing the client alone leaves the pairing valid until the server exits. Restart mobile.py for a new certificate and code.

Default access includes time and local chat. Add --context memory or --context documents to the laptop command to enable /memory or /documents followed by a question on the phone. Both flags can be used together. Answers may include private information from the selected sources. Direct data browsing, owner tokens, management operations and Swagger are unavailable on this listener.

The client checks the exact SHA-256 certificate fingerprint from the pairing code before sending the bearer token on each connection. The code is reusable during the session from the allowed IP. It does not permanently identify a device. A fingerprint mismatch stops the client. Recheck the code directly on the laptop and never bypass this check.

The listener binds to the selected private IPv4 address on TCP 8443. Peer filtering happens after the TLS handshake. If connectivity fails, check both addresses, Wi-Fi client isolation and the Windows firewall. Keep any inbound exception limited to the private profile, selected laptop address, phone source IP and TCP 8443. Do not disable the firewall, open public access or forward router ports.

## Local health and readiness

Use `/diagnostics` in the signed-in terminal for a one-time report with recovery suggestions.
The laptop API provides two checks.

- `GET /health` is public and returns HTTP 200 when the process responds. It skips all dependency probes.
- `GET /api/v1/ready` requires the laptop owner bearer token. It returns HTTP 200 with `ready` when all checks pass, or HTTP 503 with `not_ready` and individual check results. Scoped clients and mobile sessions cannot run it.

```json
{"status":"ready","checks":{"memory":"ok","disk":"ok","ollama":"ok"}}
```

The memory probe opens an encrypted snapshot, verifies the expected columns and runs SQLite quick_check. It can read the entire vault, so use it sparingly. The disk probe requires 100 MiB free on the data drive. Ollama must list the configured chat model at the local /api/tags endpoint. The probe uses a two-second socket timeout and accepts up to 1 MiB of inventory data.

If readiness fails, check the Windows profile and vault, free disk space, or run `ollama list` as appropriate. A failure leaves the service running so other features can still work. These checks do not exercise writes, model inference or optional services.

## Validate the environment before launch

From the project directory with the virtual environment active, run
`python configuration.py` for the laptop or mobile API. Run
`python configuration.py --terminal` for the terminal assistant. Both commands
work offline and exit with a nonzero status on invalid configuration. They check
syntax and settings only. Use `/diagnostics` for live local dependencies.

Use [env.example](env.example) as a reference for the optional project
`.env` file. Keep existing credentials private. Process environment variables
take precedence over file entries, including explicitly empty values.
Restart after changes. The terminal requires GEMINI_API_KEY and GEMINI_MODEL.
Account setup and password changes skip the cloud check. Offline validation
cannot verify a key with Gemini or determine whether a port is available.

| Setting | Default | Accepted values |
| --- | --- | --- |
| SOLACE_CHAT_MODEL | qwen2.5:3b | Ollama model name with optional namespace and tag |
| SOLACE_OLLAMA_PORT | 11434 | 1024–65535, matching the local Ollama listener |
| SOLACE_API_PORT | 8000 | 1024–65535, distinct from the Ollama port |
| SOLACE_TIMEOUT | 120 | 1–600 seconds for Ollama inference and embedding sockets |
| SOLACE_MIN_FREE_MIB | 100 | 1–65535 MiB for disk readiness |
| SOLACE_BACKUP_COPIES | 7 | 0–30 daily snapshots per vault. Zero disables future automatic backups. See [recovery](STORAGE.md). |

Laptop and Ollama connections stay on 127.0.0.1. Use the printed laptop URL
if you change the port. Mobile pairing retains its own address and port.
Embedding and vision models remain fixed. The application reads supported
settings directly and no longer exports arbitrary file entries to the process.
