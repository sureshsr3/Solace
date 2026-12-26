# Desktop commands

Use a private interactive PowerShell window in the project folder. Complete the one-time owner enrollment in [AUTH.md](AUTH.md) if needed. Start the standalone desktop console with the existing project environment.

~~~powershell
.\.venv\Scripts\python.exe desktop.py
~~~

This console needs Windows and the dependencies in requirements-vault.txt and requirements-monitor.txt. It works without the chat models or API server. The same desktop commands work in the normal main.py terminal.

| Command | Effect |
| --- | --- |
| `/vision describe`, `/vision ask`, `/vision text` | Describe a workspace image, ask a visual question or extract printed text. |
| /plan maximize chrome -> /inspect chrome | Preview and run a sequence of desktop commands. |
| /goal Maximize Chrome and minimize Notepad | Observe the desktop and work toward approved window states. |
| /agent Show the time and list workspace files | Select and run a supervised sequence of information tools. |
| /context show | Review the latest approved /agent run in this terminal session. |
| /context review | Evaluate the latest tool run against the original request. |
| /context correct | Propose missing local tools for a completed run and review the result. |
| /team run Explain how a bicycle changes gears | Draft, review and write a local answer. |
| /team parallel Compare solar and wind energy | Start the two independent drafts together when resources permit. |
| /team consensus What is 8 times 6 minus 4? | Check agreement on a short answer and retain conflicting responses. |
| /team auto Explain how solar panels work | Preview a task-specific team before running it. |
| /team show | Inspect numbered team messages and their sources. |
| /team stats | Check specialist timings and coordination for the latest successful team run. |
| /workflow list | List saved desktop templates. |
| /browser inspect edge https://example.com/ | Inspect one public HTML page in a disposable browser. |
| /browser read chrome https://example.com/ | Extract main text and selected source passages. |
| /browser summarize edge https://example.com/ | Summarize selected passages with local Qwen. |
| /browser ask chrome https://example.com/ What is this domain for? | Ask about a specific public page. |
| /browser links edge https://example.com/ | List eligible destinations without visiting them. |
| /browser follow edge https://example.com/ Learn more | Select a link and approve one destination read. |
| /browser research edge https://example.com/ https://example.org/ -- How do these pages describe their purpose? | Compare two to four pages with local Qwen. |
| /apps or List apps | Refresh supported applications, resolved paths and availability. |
| /find-app browser | List supported browsers without launching anything. |
| Find app studio | Search by part of a display name. |
| Open Chrome | Request Google Chrome. |
| Launch VS Code | Request Visual Studio Code. |
| Please open Microsoft Word | Request Word. |
| /open calculator | Request Calculator. |
| /open notepad | Request Notepad without a file argument. |
| /open character-map | Request Character Map. |
| /windows or Show open windows | List eligible windows with IDs, states and title previews. |
| /switch chrome or Switch to Chrome | Bring a window forward, restoring it first if minimized. |
| /minimize vscode or Minimize VS Code | Minimize a window. |
| /maximize excel or Maximize Excel | Maximize a window. |
| /restore notepad or Restore Notepad | Return a window to normal size. |
| /ocr notepad | Read text rendered in one window. |
| /screen notepad | Ask local Moondream to describe one window. |
| /understand chrome -- What is this page asking me to do? | Combine a visual estimate, OCR and available control labels into a read-only answer. |
| /snapshot save chrome | Review and keep one window summary for later comparison. |
| /visual chrome -- the blue search button | Find a labeled control visually and review it before activation. |
| /inspect chrome | Identify controls exposed by Windows accessibility. |
| /activate chrome Search | Request one exact control by label. |
| Click the Search button in Chrome | Restrict the match to buttons in Chrome. |
| /lock | End the standalone session or lock the main terminal. |
| exit | Exit the current console. |

Review the application name and executable path. Answer **y** or **yes** to approve this launch once. Press Enter to cancel. A new request always needs a new decision. The existing five-minute terminal idle timeout and owner passphrase checks apply while waiting for approval.

## Local image analysis

Install the optional image dependency with `.\.venv\Scripts\python.exe -m pip install -r requirements-vision.txt`. For descriptions and questions, start local Ollama and run `ollama pull moondream` once. Text extraction uses the OCR languages installed in Windows and works with Ollama stopped.

Place a single-frame PNG, JPEG or WebP directly in the project's `workspace` folder. Use a regular file up to 10 MB and 16 megapixels. Enter the filename without quotes in the authenticated terminal.

~~~text
/vision describe garden photo.jpg
/vision ask garden photo.jpg -- What color are the flowers?
/vision text receipt.png
~~~

Check the filename and approve each read. Solace corrects orientation, scales the longest side to at most 1280 pixels, flattens transparency onto white and strips metadata in memory. Visible private details remain readable. Crop sensitive areas before use.

The result is a display-only estimate. Solace skips chat history, caching and cloud fallback. The audit records the outcome without the filename, question or answer. Filters can miss sensitive content. OCR combines lines into plain text and can misread numbers or columns. For small print or results over 4,000 characters, try a tighter crop.

## Discovery and matching

The supported catalog covers Calculator, Notepad, Character Map, Google Chrome, Edge, Brave, Firefox, Visual Studio Code, Word, Excel, PowerPoint and OneNote. Solace checks known executable locations each time you list or request an app. It checks the Windows system directory or Program Files, including the x86 folder. Chrome, Brave and VS Code also have per-user locations. A machine installation takes precedence. An unavailable entry can mean a custom installation location.

Use **open**, **launch** or **start** followed by a name, or use **/open** with the same name. These direct requests stay in the local terminal handler even if the name is unknown. Use /local for a general question that starts with one of these verbs. Matching ignores capitalization and accepts aliases such as calc, MS Edge, VS Code and Power Point. Ambiguous requests like “open browser” and spelling suggestions like “open chorme” require a new request with an exact name. They never select an app automatically.

The launcher accepts no command lines, paths, filenames, URLs or additional arguments. It ignores PATH and shortcuts. It rechecks the path, file identity, size and modification time after confirmation. These checks do not authenticate a software publisher. Only approve apps and locations you trust. Windows may hand a request to an existing app or restore previous app state. A successful request means Windows accepted the launch. It does not verify the foreground window. Closing the console leaves opened apps running.

## Choosing a window

Use **/windows** in an authenticated, private terminal. A listing can reveal document and tab names. Solace escapes control characters and masks titles flagged by the privacy filter. Titles and window IDs are excluded from the security journal.

When an app has several windows, copy the ID including the leading # into the command, for example **/switch #a13b24cd**. Use the actual ID from your listing. IDs can change when a title changes or the assistant restarts. Each action asks for confirmation. If the window closes, changes identity or gets a different title before execution, list the windows again.

Only visible, enabled, titled top-level windows belonging to a supported executable are eligible. Dialogs with owners, tool windows, cloaked windows and apps managed by a different executable can be absent, including some Microsoft Store apps. Window actions never start an app or close it. Windows can prevent focus changes. A minimized window might be restored even if the focus request fails.

## Remembering a window

Use the same local setup as `/understand`. Choose a window with `/windows`, then try the following in the signed-in terminal. Change something in the window between saving and comparing.

~~~text
/snapshot save notepad
/snapshot show
/snapshot compare notepad
/snapshot clear
~~~

Approve a single read, then review the proposed text before saving it. Saving replaces the one previous summary. Declining leaves that summary intact. Solace holds up to 1,000 summary characters, up to ten reviewed control labels and window identifiers in session memory. The snapshot excludes screenshots, raw OCR and window titles as separate data. Visible private details can still appear in generated text and terminal scrollback.

Comparison requires another approved read of the same running window. The title can change, so verify the selected tab or document. Solace compares the two partial label lists directly and shows the earlier estimate alongside a fresh one. Only current observations go to the models. The result is an estimate, and a missing detail does not prove that it disappeared. Comparison leaves the saved summary unchanged. Solace does not monitor the screen between commands.

Use `/snapshot clear` to discard the summary. Resetting the conversation, locking or leaving the session also clears it.

## Understanding a window

Run `/windows` and choose a restored window. Use the local image dependencies above, Windows OCR, and a running Ollama with both `moondream` and `qwen2.5:3b` installed. If the text model is missing, run `ollama pull qwen2.5:3b`.

~~~text
/understand notepad
/understand #a13b24cd -- What does the dialog say and what options are available?
~~~

After one approval, Windows OCR and Moondream use the same resized screenshot. Windows accessibility supplies up to ten filtered control labels in a separate read. Local Qwen combines the visual estimate with available text and labels. The heading lists the inputs used. If neither text nor labels are available, try `/screen` for a visual estimate alone.

The answer describes the captured moment. Controls may change between reads, long text is shortened, and models can misinterpret the screen. Check important details in the app. Avoid windows containing private information. Filters can miss sensitive content. This terminal command has no tools, chat history, cloud fallback or automatic actions. The answer remains visible in terminal scrollback.

## Finding a control by appearance

Use `/windows` to select a restored window. With local Moondream running, enter a short description of one visible, labeled control.

~~~text
/visual chrome -- the blue button below the search box
/visual #a13b24cd -- the tab at the far left
~~~

The first approval lets Solace send one client-area screenshot to local Moondream and inspect Windows accessibility controls. Avoid windows showing private information. Solace looks for a single supported, enabled control whose label matches the model's answer exactly, ignoring case and surrounding whitespace. Missing, ambiguous or incomplete matches stop the action. Use `/inspect` to review available controls.

The model can misread a label or choose a different control. Check the window, label, location and proposed operation before the second approval. Decline if anything looks wrong. Solace rechecks the control identity before activation. It never clicks model-generated coordinates. This command is available only in the interactive terminal and cannot run in plans. For a description alone, use `/screen`.

## Reading a window

For a visual overview, start Ollama with Moondream installed and use the image dependencies above. Run `/windows`, restore the target if minimized, then enter an app key or replace the example ID with a current one.

~~~text
/screen notepad
/screen #a13b24cd -- Which panel is visible on the left?
~~~

Check the window and question before approving. The window can change while you decide. Solace requests one client-area image from that app, checks the window identity and size around capture, and sends the resized image to local Moondream. Visible private details can reach the model. Avoid sensitive windows. There is no whole-desktop fallback, saved screenshot, automatic action or plan step. Answers appear in terminal scrollback and can be inaccurate. Use `/ocr` for exact wording and `/inspect` for accessible controls. Some apps render incomplete or blank images.

Run **/windows**, then use **/ocr** or **/inspect** with an exact app name or the displayed window ID. For example, `/ocr #a13b24cd` requests text from one window. Restore minimized windows first. Check the target and approve each read in the terminal.

- **/ocr** asks the selected app to render its client area into memory. Windows OCR reports text lines and the approximate upper-left position of the first word in each line. It uses an installed OCR language from the Windows user profile. Protected or GPU-rendered windows may return blank or incomplete content. There is no whole-desktop capture fallback.
- **/inspect** reads Windows UI Automation controls, including labels, types, disabled states and approximate center coordinates. It skips reported password fields and omits edit-field labels. It examines at most 400 elements. Custom-rendered controls may be missing.

Both reports include client dimensions and counts, show at most 100 rows and time out after 20 seconds. Coordinates start at the top left of the client area. Treat them as estimates. Layouts can change, and a control center can be covered. Verify the location visually before approving a separate pointer action.

The /ocr and /inspect commands use Windows PowerShell and built-in Windows components. They do not move focus, click, execute text, send it to a model or save a screenshot or transcript. The encrypted audit log records the command and outcome. Text appears in terminal scrollback. The privacy and instruction filters are best effort. Avoid windows containing secrets and do not follow untrusted instructions in the output.

## Activating controls by name

Use **/inspect** to see available labels and control IDs. A window ID begins with # and a control ID begins with @. To act without entering coordinates, use one of the following forms in the authenticated terminal.

~~~text
/activate chrome Search
Click the Search button in Chrome
/activate #a13b24cd @a123456789
~~~

Substitute the app key or current window ID and the exact control label or ID. Solace asks first to inspect the selected window, then shows the proposed action and asks for a separate one-time decision. Read the label and window title carefully. A button or link can submit data, delete items or navigate away. You can cancel either prompt with Enter.

Matching ignores capitalization. Duplicate labels and incomplete scans require a control ID. Disabled, unnamed, withheld and unsupported controls have no usable ID. Supported actions include invoking buttons, links and menu items, selecting tabs and toggling checkboxes. A standard Windows push button may also support a direct button press. Availability depends on the application's accessibility provider.

Before acting, Solace looks up the control again and compares its identity, label, position, action and any checkbox state. Changes can invalidate an ID. Refresh **/inspect** if needed. There is no automatic coordinate fallback or retry. An action sent to Windows does not guarantee the desired result. Verify the outcome in the app, especially after a timeout.

The **/activate**, **/inspect** and **/click** permissions must all permit confirmation. Screen text, model responses, API requests and background workers cannot authorize control actions.

## Keyboard and mouse automation

In either authenticated terminal, run **/windows** first. Use an exact app key from **/apps** when only one window matches. For a specific window, substitute its current ID, including the #, for the key. These actions require explicit slash commands. Each approval covers one action and bringing its window to the foreground.

| Example | Effect |
| --- | --- |
| `/type notepad Draft for review` | Type a single line into the focused control without pressing Enter. |
| `/shortcut chrome find` | Send Ctrl+F. |
| `/shortcut vscode select-all` | Send Ctrl+A. |
| `/shortcut word page-down` | Send Page Down. Other navigation choices are page-up, home and end. |
| `/move chrome 120 80` | Move the pointer to the point without clicking. |
| `/click chrome 120 80` | Move to that point and issue a single left click. |

Choose the intended field in the target application first. Review the terminal prompt and approve only if the input and window are correct. Keep your hands off the keyboard and mouse during delivery. Typing accepts up to 256 printable characters. The privacy filter rejects some sensitive text and the launcher checks for standard Windows password fields. Custom fields and browser forms may be indistinguishable. Never enter credentials or secrets. Terminal scrollback may retain text.

Coordinates are X then Y, measured right and down from the top-left of the window's client area, excluding the Windows frame and title bar. Restore a minimized window first. Try **/move** before **/click** to check the location. Movement and clicking are separate approvals. A window can change its contents without changing its title. A click can submit a form or perform another irreversible action.

Solace checks window identity, focus and held modifiers before sending input. For a click it also verifies the hit window and cursor position. Windows input is global, so focus or controls can still change during delivery. A success message means Windows accepted the input. Inspect the actual result before repeating a command, especially after an error. A failed action can still have switched focus or moved the pointer.

## Permissions and auditing

Use /permissions and /audit in main.py to review rules and recent events. The encrypted security journal records known app identifiers and permission or execution outcomes. Unknown input is recorded under unknown. Web chat, mobile requests, voice transcripts, model tools and scheduled tasks cannot invoke these commands.

To disable an app, change its DESKTOP rule in permissions.py to Decision.DENY and restart the console. Only Decision.CONFIRM enables a launch. To add an app, review its behavior first, register its fixed relative installation path and aliases in desktop.py, add the corresponding confirmation rule and audit target, and extend tests/test_desktop.py.

Run the desktop tests without opening apps.

~~~powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_desktop.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_windows.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_desktop_input.py
.\.venv\Scripts\python.exe -m unittest discover -s tests -p test_screen_reader.py
~~~

## Multi-step desktop plans

In either authenticated terminal, try this with one Chrome window already open.

~~~text
/plan maximize chrome -> /inspect chrome
~~~

Separate 2 to 8 steps with `->`. The separator is reserved even inside typed text. Use up to 2,400 printable characters. Plans support /apps, /open and the window commands, including direct phrases like "switch to Chrome". Nested plans, background work and model requests are excluded.

Review the numbered preview before starting. It shows your arguments, including typed text. Each step keeps its usual permissions and prompts. The terminal displays results as it goes. Screen text never becomes a command. Audit events omit arguments and screen contents.

Solace checks syntax before starting and resolves live targets at each step. Use a window ID from /windows when multiple windows match. A launch can finish before its window is ready. If a step fails, you decline an action or you lock the session, later steps do not run. Earlier actions remain in effect. Check the desktop before retrying.

## Browser inspection

Install Edge or Chrome in a supported location shown by /apps. For a new environment, install the optional Playwright dependency using the project interpreter.

~~~powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-browser.txt
~~~

In either authenticated terminal, use one of these commands.

~~~text
/browser inspect edge https://example.com/
/browser inspect chrome https://example.com/
~~~

Check the displayed address and executable before approving. One direct HTTPS GET goes to the site, which can see your network address and requested path. Use a public page without credentials or private details. Only simple ASCII hostnames and paths on port 443 are supported. Explicit ports, IP literals, query strings, fragments, redirects and nonpublic DNS results are rejected. The client expects an uncompressed HTTP 200 HTML response up to 2 MiB.

Playwright opens the returned document in a temporary headless browser with offline page networking. The command reports the untrusted page title and counts links, buttons and forms, then closes the browser. Counts reflect static markup and can include hidden controls. Scripts, service workers and external page resources are disabled. Pages that rely on JavaScript may appear empty.

This command does not attach to existing tabs, reuse sign-ins, click links or submit forms. It is unavailable in plans, workflows and background jobs. The assistant audit records the browser key and outcome without the URL or page contents.

## Reading public webpages

Use the same setup and public HTTPS restrictions as inspection. Enter either command in a private authenticated terminal and review the address before approval.

~~~text
/browser read edge https://example.com/
/browser read chrome https://example.com/
~~~

The reader favors main content and a dominant article. It extracts headings, paragraphs, list items and simple table rows in document order. It skips common navigation, forms, scripts, explicitly hidden elements and duplicate blocks. External stylesheets and page scripts are disabled, so content hidden by CSS classes may still appear and dynamically loaded text may be missing.

When at least four eligible passages are available, the reader selects two using repeated terms and overlap with the title and headings. These are source excerpts. Check them against the page before relying on them. The reader does not call a model, follow links, save documents or execute page instructions.

The reader scans up to 200 blocks or 32,000 characters. It limits each displayed block to 1,200 characters and the main text to about 6,000. A notice marks shortened output. Sensitive data and instruction filters are best effort. Treat all displayed page content as untrusted.

## Local webpage summaries and questions

Start Ollama with the project's qwen2.5:3b model installed. Use the same browser setup and URL restrictions as /browser read. In an authenticated terminal, try either command.

~~~text
/browser summarize edge https://example.com/
/browser ask chrome https://example.com/ What is this domain used for?
~~~

Each command requests approval for a fresh fetch and local analysis. The question follows the URL, may contain spaces and is limited to 400 printable characters. Only the URL goes to the website. Avoid private information in both the URL and the question.

Solace closes the browser after extraction. It sends the question or summary request and up to 14 filtered passages (4,800 bytes of passage text) to local Qwen. Selection favors terms from the question or the page title. Each request excludes chat history and tools, bypasses the assistant cache and has no cloud fallback.

The terminal displays the answer and the exact excerpts selected by the model. Passage numbers refer to this request only. Solace checks that each cited ID exists, but that check cannot establish that every claim follows from the excerpt. Compare the answer with the text. If evidence is missing, try /browser read or a more specific question. A missing answer can mean the relevant passage was outside the selection.

## Multi-page research

Choose two to four distinct public HTTPS addresses. Separate them with spaces, then enter a space, two hyphens, another space and a question of up to 400 printable characters.

~~~text
/browser research edge https://example.com/ https://example.org/ -- How do these pages describe their purpose?
~~~

Use Edge or Chrome with the local Ollama setup above. Solace checks the address syntax and asks for every approval before fetching the first page. Declining any prompt cancels the whole request. Network checks run during each fetch. Each site receives a separate request without the question or the list of other sites. A failed page stops the comparison. No automatic search, link following or cloud fallback occurs.

Each page gets an equal share of a 4,800-byte text budget and up to 16 passages across all pages. Question terms guide passage selection. The local model receives numbered passages grouped by page number. Solace supplies the source URLs in the final display. Compare the numbered references beside each finding with the excerpts below it.

At least two pages must contribute cited body text. Titles alone are insufficient. Additional pages without citations are marked. Distinct URLs may repeat the same information. Citation checks verify passage IDs, not accuracy or independence. Review the excerpts before relying on the comparison.

## Research memory

Use /research save instead of /browser research when you want to keep a new comparison. Ordinary browser comparisons stay temporary. Choose a unique name starting with an English letter and containing up to 40 letters, digits, underscores or hyphens. Names are case-insensitive.

~~~text
/research save domains edge https://example.com/ https://example.org/ -- How do these pages describe their purpose?
/research list
/research show domains
/research search illustrative examples
/research ask What are these domains used for?
/research delete domains
~~~

Each website needs approval as usual. After a successful comparison, review the report and approve storage separately. The encrypted local [vault](STORAGE.md) keeps the UTC save time, question, report, source URLs and cited excerpts. It excludes full HTML. Existing names cannot be overwritten. Save a fresh comparison under another name to track changes.

Search uses keyword overlap with report names, original questions and excerpts. It needs no running model. Ask uses local Qwen with up to ten matching original excerpts across reports and a 4,800-byte text budget. It excludes generated findings from the evidence. Follow-up citations point to the saved report, timestamp, original passage number and URL. Check those excerpts before relying on an answer. Saved information may become outdated.

All commands require the authenticated terminal. Recall does not contact websites or automatically inject research into chat, personal memory or shared document searches. Delete requires confirmation. Existing backups may retain deleted research.

## Finding and following links

Use either supported browser in an authenticated terminal. For example, if the source page has a link labeled Learn more, try these commands individually.

~~~text
/browser links edge https://example.com/
/browser links edge https://example.com/ learn
/browser follow edge https://example.com/ Learn more
~~~

The first approval permits one source fetch. Solace inspects up to 300 eligible anchor candidates and displays up to 15 matches. A filter ranks exact labels, phrases and matching words in labels or paths. Relative links resolve against the document address or a supported HTML base address. A different destination host is marked explicitly.

To follow a specific result, replace Learn more with its displayed @ID. Each command fetches a fresh source. An ID depends on the label and destination, so a changed link can invalidate an old selection. Duplicate labels or partial matches require choosing a listed @ID. Press Enter to cancel. Listing links never fetches their destinations.

Check the full destination address before the separate approval. Page labels are untrusted. One approved destination is fetched and displayed using /browser read. The command does not trigger page click handlers, submit forms, reuse cookies or follow further links. The same public HTTPS and static HTML restrictions apply to both pages. Links containing queries or fragments, marked downloads and JavaScript links are excluded. Sites that redirect may fail.

## Reusable desktop workflows

In either authenticated terminal, save a named sequence of two to eight /plan steps. Saving only stores the template. With one Notepad window open, try these commands one at a time.

~~~text
/workflow save draft /switch notepad -> /type notepad {text}
/workflow list
/workflow show draft
/workflow run draft
~~~

Enter a short note at the text prompt. Check the numbered preview, then approve each action individually. Confirm that the intended editor has focus before approving typing. The same value fills every {text} slot in this run. A slot must be the entire value of a /type step. Enter cancels at the prompt. Use up to 256 printable characters without sensitive details or the reserved -> separator.

Use a name starting with a letter and up to 39 additional letters, digits, hyphens or underscores. Names are case-insensitive. Use app names and stable control labels. Temporary window and control IDs, nested plans and background commands are excluded. To replace a workflow, save again under the same name and review both versions. To remove it, enter `/workflow delete draft` and confirm.

Templates persist in the [encrypted local vault](STORAGE.md). Literal text is saved with the template. Runtime values appear in the private terminal preview and go to the target app, but are excluded from the template and audit log. The privacy filter is best effort. Avoid entering secrets.

Runs use current permissions and the explicit /plan sequence. They stop on failure or cancellation and cannot run unattended. No model call is needed.

## Local specialist team

Start Ollama with qwen2.5:3b available. Use either authenticated terminal.

~~~text
/team roles
/team run Explain how a bicycle changes gears in three sentences.
/team analyst Compare two approaches to organizing a reading list.
/team reviewer Check this calculation for errors. Eight rows of six seats minus four reserved seats leaves 42.
/team writer Rewrite this more clearly. Our meeting will be taking place at noon.
~~~

A team run uses four sequential requests to the same local model. The analyst drafts an answer. The reviewer first answers the original task without seeing the draft, then compares both answers. The writer receives both answers and the review. Solace displays all four responses with role labels. Standalone roles receive only the task you enter, so include the material to review or rewrite.

Keep the task to 800 printable characters and avoid personal or sensitive information. Each response is limited to 1,800 UTF-8 bytes. Invalid or filtered responses stop the run. Ctrl+C cancels it. Roles receive no chat history, tool access or permission to execute actions. Team memory is separate from /context and saved missions.

These roles share one model and can make the same mistake. A reviewer can also flag a correct answer. Check important claims independently.

## Consensus and disagreements

Use consensus for questions with a short, checkable answer. State any required units or option labels in the task.

~~~text
/team consensus What is 8 times 6 minus 4?
/team show
/team ask Which messages agreed on the answer?
~~~

The analyst and independent reviewer each receive the original task in separate local requests. Each returns a conclusion and a brief explanation, or abstains with an explanation. Two matching conclusions finish the run. Otherwise an adjudicator receives the same task without seeing either earlier answer.

Solace compares nonempty conclusions after normalizing whitespace. Signs, units, punctuation and capitalization remain significant. Equivalent wording can therefore remain unresolved. The controller records the matching message numbers, keeps dissenting responses visible and reports unresolved disagreements when no pair matches. A malformed or filtered response stops the run and preserves the previous record.

All responses use the same local model. Agreement does not verify correctness. Review the explanations, especially when one response differs. Use /team run or /team parallel for open-ended writing. Those commands retain their original review and writing stages.

## Parallel team execution

In either authenticated terminal, request the full team with parallel drafting.

~~~text
/team parallel Compare two approaches to organizing a small library.
/team show
~~~

The analyst and the reviewer's independent check each receive the same original task. Two worker threads make separate local model requests without inheriting the terminal session or previous messages. After both drafts validate, the reviewer compares them and the writer receives the comparison and both drafts. Message numbers stay in the same order as /team run, even when the second draft finishes first.

The resource monitor determines the initial capacity. Two slots allow concurrent drafts, one switches to sequential execution and zero prevents starting. Ollama can queue requests internally, so parallel mode does not guarantee a faster result. Use /team run to request sequential execution directly.

The two concurrent drafts share a 150-second deadline. If either fails, Solace requests cancellation of the other and discards late outputs. Ctrl+C interrupts the run. The previous team record stays intact until all four responses succeed. A session lock clears the record.

## Team performance and outcomes

Run `/team stats` after a successful team request in either terminal. It reads the current session record without calling Qwen. The report excludes the task, answers and follow-up instructions.

Elapsed time spans the start of the first specialist to the end of the last. It excludes automatic workflow selection, approval time and later /team send requests. Follow-up durations appear separately. The input count measures earlier messages supplied to a specialist. The original task does not count.

Parallel mode reports the time when both draft requests were outstanding. Ollama may serialize inference internally, so overlap alone cannot establish a speedup. A sequential fallback appears explicitly. Consensus reports the agreement count or an unresolved result, plus abstentions. Agreement is not a measure of accuracy.

Failed runs preserve the last successful report. Clearing the team record, locking or leaving the session removes the timings.

## Shared team memory

Use the same authenticated terminal for the following sequence.

~~~text
/team run Explain how solar panels generate electricity.
/team show
/team send 4 writer Rewrite this for a ten-year-old.
/team ask How did the wording change?
/team clear
~~~

Each successful team or standalone run replaces the previous record. Cancelled or failed runs leave it intact. Use /team show to check the message numbers before sending. The full workflow records the analyst draft, independent check, comparison and final answer as messages 1 through 4. The independent check has no message inputs. Shorter workflows use consecutive numbers starting at 1.

With /team send, choose one message number, one role (analyst, reviewer or writer) and a new instruction. The recipient receives only that message and your instruction. Its response is appended with a reference to the source. The record holds eight messages total.

With /team ask, local Qwen sees your question and up to 4,800 bytes of message excerpts divided among the entries. The response cites message numbers. It does not append a message or rerun the team. Check important claims against the full messages.

Solace keeps the record in session memory. Clear it with /team clear, reset in the main terminal, lock or sign out. Clearing memory does not erase text already displayed in terminal scrollback.

## Automatic team coordination

Use `/team auto` to let local Qwen select a workflow for a text task. Include the material you want reviewed or rewritten in the same request.

~~~text
/team auto Rewrite this more clearly. The meeting will be taking place at noon.
/team auto Review and rewrite this sentence. She are ready.
/team auto Calculate 8 times 6 minus 4 and verify the result.
~~~

| Task | Proposed sequence |
| --- | --- |
| Draft, summarize or rewrite | Writer |
| Critique supplied material | Reviewer |
| Review and rewrite | Reviewer, then writer |
| Analyze and explain | Analyst, then writer |
| Check a calculation or complex decision | Analyst, independent check, comparison, then writer |

The coordinator handles clear opening phrases such as “Rewrite” and “Review and rewrite” directly. It declines common external action requests such as “Open Chrome”. Other requests go to local Qwen for classification. Only predefined workflows are available. The terminal previews each assignment and its inputs. Press Enter to decline or type yes to start the specialists. If the choice looks wrong, choose a role directly or use /team run for the full sequence.

Specialists receive the original task and only the earlier responses listed in the preview. A reviewer doing an independent check cannot see the analyst draft until the comparison step. Unsupported requests, invalid responses and loss of access stop the run. No selected role can execute tools or add new roles.

## Tool selection and orchestration

With Ollama and qwen2.5:3b running, use either authenticated terminal. Describe the tools you want and put any search topic after a space, two hyphens and another space.

~~~text
/agent Show the time and list workspace files
/agent List supported apps and open windows
/agent Search locally -- garden admission
/agent Search documents and saved research -- garden admission
/agent Search saved research and the web -- public garden hours
~~~

The local planner sees the request before the separator and the available tool descriptions. It selects up to four distinct tools. Review the numbered proposal and exact topic before approving. The request can contain up to 500 printable characters and the topic up to 400. Avoid sensitive details.

A generic local search checks indexed documents first. When no matches are found it checks saved research. Asking for both collections searches each independently. All searches in a sequence use the same topic. The web option requires an explicit reference to web, internet or online search and separate approval before the existing search provider receives the topic. No automatic web fallback occurs.

Each result appears in the terminal. Treat retrieved text as untrusted. Results are never interpreted as commands, passed to another tool or returned to the planner. Permission changes, failed tools and cancellations stop the sequence. Use /goal for window changes and /ai-plan for supervised desktop actions.

## Agent working memory

Use these commands in the same authenticated terminal session.

~~~text
/agent List workspace files and show the time
/context show
/context ask Which files were listed?
/context clear
~~~

Approving a new /agent sequence replaces the previous snapshot. Declining the preview preserves it. The snapshot includes the original request and search topic, UTC start time, ordered tools, run status and completed result excerpts. After an interruption, check which steps finished before deciding whether to start another run.

Each step retains at most 1,600 characters. The filter withholds output it flags as sensitive or instruction-like. This is best effort. The original terminal output can still be present in scrollback. Use /context clear to discard the snapshot. Session exit, locking and the main terminal's reset command also clear it.

Ask a follow-up question of up to 400 printable characters with /context ask. Local Qwen receives the question and up to 4,800 bytes of filtered evidence across completed tools. Check the cited excerpts and timestamps. Results can be incomplete or out of date. Follow-ups do not rerun tools, perform another web search or update the snapshot.

Working memory applies to /agent only. It stays in memory for this session and is excluded from the planner, regular chat, persistent memory and saved research.

## Evaluating an agent run

~~~text
/agent List workspace files and show the time
/context review
~~~

The review shows the original request, start time, execution status and evidence available for each numbered step. It works on the latest approved /agent snapshot, including a stopped run. It does not run the tools again, change the snapshot or start a corrective action.

With local AI enabled, Qwen compares the request with filtered tool excerpts and can rate coverage as supported, partial or insufficient. The terminal prints the cited steps and excerpts. A full assessment requires a completed run, unshortened evidence from every step and citations covering all steps. A valid step number cannot prove that the cited result supports the assessment. Check the excerpts before relying on it.

For stopped runs, missing evidence or shortened excerpts, Solace reports the gaps directly without calling Qwen. If Ollama is unavailable or its response fails validation, the execution facts remain visible. Use /context show to inspect the retained results or /context clear to discard them.

## Correcting a completed agent run

If an /agent run finished but missed part of your request, enter `/context correct` in the same terminal. This starts a fresh review. A partial or insufficient assessment with usable evidence can lead to one proposed correction. For example, if you asked for workspace files and the time but only the file listing ran, Solace can propose checking the time.

The planner sees the original request before the topic separator, completed tool names and a limited list of available choices. It receives no tool outputs or reviewer prose. Solace matches English keywords for time, files, windows, apps, documents, research and local search. Other wording may produce no proposal. Review the additional tools before accepting. Searches reuse your original topic. Web access and repeating an earlier tool are excluded.

The combined sequence is limited to four tools and one approved correction. Declining preserves the original snapshot. After approval Solace appends results and reviews the combined evidence. Check /context show for the correction boundary. A stopped run, missing or shortened output, invalid review or already supported request cannot automatically trigger more work. Start a fresh /agent request if needed.

## Goal-driven window management

Use the authenticated desktop or main terminal with Ollama and qwen2.5:3b available. Try one goal at a time.

~~~text
/goal Maximize Chrome and minimize Notepad
/goal Open Notepad and maximize it
/goal Focus Chrome
~~~

Local Qwen translates the request into proposed conditions. Review them for omissions or mistakes before allowing observation. The controller checks each condition against live window metadata, asks for approval for one unmet action and checks the whole set again. It skips satisfied conditions. Only the original request and allowed app keys go to the planner. Titles, screen contents and previous conversations stay out of the request.

An explicit open request means a matching window should exist. A minimized window counts as open. Specify maximize or restore if needed. Placement can be maximized, minimized or normal. Only one app can have focus, which is applied last. Successful verification describes the approved conditions at the final observation. It cannot guarantee that the model captured every detail of your request or that the desktop will remain unchanged.

The controller accepts at most eight conditions and attempts each action at most once. It waits up to about three seconds after a launch. A changed window identity, ambiguous target, denied action or failed verification stops the run. Earlier changes remain in effect. Enter /lock at an approval prompt to end the session. Use /windows and a targeted command if several windows match.

Use /ai-plan for typing, reading or control activation. The goal controller is limited to window management in the foreground terminal. It cannot schedule itself, submit browser actions or run tools in the background.

## AI-assisted plans

Start Ollama with the project's qwen2.5:3b model available. In either authenticated terminal, name the app and describe the desired actions. For example, with the relevant window already open, try one of these goals.

~~~text
/ai-plan Maximize Chrome and list its controls
/ai-plan Switch to Notepad and type Hello World
~~~

Solace sends the goal (up to 800 printable characters) and command instructions with enabled app keys to local Ollama. It excludes chat history, live windows, screen contents and memory. The request bypasses the assistant cache and has no cloud fallback. Avoid private details. The privacy filter is best effort.

Review all proposed steps, including the target app and any text. The model can misunderstand your intent. Decline and rephrase or use /plan to specify the sequence yourself. A proposal can contain one to eight commands. Generated steps must use app keys for targets. Typed text and control labels must occur in the goal. Coordinates, nested plans and arbitrary shell commands are excluded.

Approval starts the same supervised execution as /plan. Inspection results are displayed locally and never fed back into the model. If a step depends on reading the screen first, inspect it separately and request the next action afterward.

## Adaptive execution for AI plans

Try `/ai-plan Maximize Chrome and list its controls` with one Chrome window already maximized. After you accept the initial proposal, Solace can offer to skip the redundant maximize step. Review the remaining steps and approve the change or decline to stop. The inspection still needs its own approval.

Before each targeted window action, Solace checks live window metadata locally. After a launch, it waits up to about three seconds for a matching window on first use. Missing or ambiguous app targets can trigger supervised window recovery. If a window is minimized before /ocr, /inspect or /activate, Solace can propose inserting /restore. Both commands in this revision use the observed window ID so a replacement window cannot silently take its place.

Each AI plan allows two accepted revisions and at most eight executed steps. A revision changes pending work only. Declining it leaves completed work in place. Failed or cancelled actions are never replayed. Explicit /plan sequences keep their original order.

These rules use window state only. They do not infer whether a button achieved its intended effect, interpret screen text or send observations to the model. The final counts track executed steps and accepted revisions.

## Checking whether an AI plan met its goal

After an /ai-plan sequence finishes, Solace rechecks the last requested maximize, minimize or restore state for each original window. This includes approved skips and inserted restores. A changed title can invalidate the window identity. A launch check looks for an available app window for up to three seconds, which cannot prove a new instance opened. If a check fails, the goal stays unconfirmed.

Focus is checked when switching. Review any text or controls displayed by a read step. For typing, shortcuts and control activation, check the actual effect in the app. Solace does not capture another screenshot or send these results to a model.

When automatic checks pass, the terminal repeats your original goal and asks whether it was met. Answer yes to confirm, no to mark it incomplete, or press Enter to leave it unconfirmed. None of these answers repeats or undoes an action. The audit journal records plan execution and goal feedback separately, without the goal text, window titles or screen contents. Manual /plan sequences retain their existing completion report.

## Recovering a missing or ambiguous window

Try `/ai-plan Switch to Chrome and list its controls` with two Chrome windows open. Before the switch, Solace displays matching windows locally. Enter one listed #ID to propose that window for the remaining Chrome steps up to the next explicit Chrome launch. Review the revised sequence before accepting. Each action still requires its normal approval.

If no window matches, bring the app up yourself and approve one rescan. Solace never launches an extra copy during recovery. A rescan that finds multiple windows still requires an explicit selection. The approved revision counts toward the two-revision limit.

Press Enter to cancel selection. Invalid IDs, changed window identities, denied permissions and unsuccessful rescans stop the plan. Recovery applies only to an unresolved app key before execution. Solace never substitutes another window for an approved ID, retries an uncertain input or repeats earlier actions. Window titles and choices stay out of model requests and audit records.
