# Solace personal installation

## Live trial on this laptop

### Voice control of the active window

Keep the target app in front. Say **What's on my screen?** for a quick
text and controls overview, **Read this page** for OCR, or **Explain this
chart** for slower local visual analysis. Say **yes** or **cancel** when
prompted. Screen content may be spoken aloud. Use in private.

Try **Scroll down**, **List buttons**, **Click number one**, or **Click Next**.
With Chrome, Edge, Brave or Firefox in front, say **Next tab** or **Previous tab**.
Routine clicks run immediately. Solace asks about sensitive controls and private
windows based on labels and window titles. These checks can miss sensitive content.
Say **Type hello** with an editable field focused. Solace doesn't press Enter.
Visible controls vary by app. Some apps expose no controls, and visual
descriptions can be wrong. Handle sensitive actions yourself.

### Starting Live

**Solace Live** starts minimized at Windows sign-in. It uses your unlocked
Windows profile and encrypted owner record. No separate Live password is required.
Open the Live shortcut to restart manually if you stopped it.
Keep the laptop awake and unlocked and leave the Live terminal running.
Wait for the spoken greeting. Switch to another app and say **Hey Solace**,
pause for the tone, then ask your question in English. After each reply,
start speaking within 15 seconds to continue without another wake phrase
or tone. Anyone nearby can speak during this window. Silence returns to
wake mode. Say **Go to sleep** to return immediately and clear chat context.
Try these examples in order.

1. "What time is it?"
2. "What is twelve times five?"
3. "Search for NASA's latest Mars rover news."
4. "Open Notepad and Calculator, then maximize Notepad." Solace checks visible windows after
each step. During this conversation try **minimize it** or **restore it**.
If multiple windows match, choose one manually. Say **list apps** for
supported names. Chrome profile selection is a separate voice flow.

For hands-free Chrome and Gmail, say **Open Chrome**, pick a profile by
name or its spoken list number, or say **list profiles**. You can also say
**Open Chrome with the Movies profile** in one request. Say **Open Gmail**.
Say **Write an email**, dictate the address, subject and message
in separate turns. For local writing assistance start the message with
**Draft for me**. After the readback say **change recipient**, **change
subject**, **change message**, **cancel** or **open draft**. Anyone nearby
can hear and confirm. Use in private. The compose link contains the draft
and can appear in browser history and process details. Check the first
signed-in Gmail account in the selected profile. Send manually in Gmail.
Standby clears the selected profile and unfinished draft.

Say **Set an alarm**, give a local time such as **7 AM** or **in ten minutes**,
and listen for the scheduled time. Say **cancel alarm** to cancel.
One audible alarm is available while Live runs and Windows stays awake and
unlocked. Locking Windows or closing Live discards it. This does not create
a persistent Windows Clock alarm.

Windows listens for the wake phrase. Local Whisper transcribes your English
question after the tone and each follow-up. Pause for about a second to finish, then allow
a few seconds for the transcript to appear beside `Heard>`. Anyone nearby could wake
Solace. Avoid sensitive queries. Search, research and recognized current
information questions send the query text to web search providers. Links
appear in the terminal. Solace summarizes search snippets locally and
does not automatically review complete websites. Other general questions
go to local Ollama. Short chat context clears after five idle minutes.

Live mode uses your desktop neural voice choice or Heart by default.
The mic stays open during replies, keeping only the latest 128 ms in memory
for the next turn. Wait for speech to finish. Say **Hey Solace**, wait for the
tone, then say **Stop listening**. Alternatively press Ctrl+C in the Live
terminal or close it. Locking Windows stops listening and clears chat context.
Live resumes after unlock. To disable automatic startup, remove the Solace Live
shortcut from the folder opened by Win+R and `shell:startup`.
The dashboard and chat server are separate.

See LAPTOP-ACCEPTANCE.md for test results, the owner trial and the command
to rerun automated laptop checks.

## Dashboard and Windows startup

Open **Solace Desktop** to show the dashboard. Opening the shortcut again
brings the existing dashboard or chat forward. Minimize the dashboard or
choose **Hide in tray** to leave it in the Windows notification area.
Click the orange Solace icon to restore it. Look under the hidden icons
arrow if needed. Right-click for Desktop chat, Check laptop or Exit dashboard.
Close the chat window before exiting the dashboard.

**Start in tray when I sign in to Windows** is optional and off by default.
Check it to start just the dashboard at your next Windows sign-in. Uncheck it
to remove the per-user startup shortcut. Startup leaves chat, microphone and
phone access off. Closing the dashboard with X exits it. Running terminals
remain independent. Stop local chat with Ctrl+C in its terminal.

## Start a session

Open **Solace Desktop** for the graphical dashboard. Choose **Start local chat**
and sign in privately in the terminal. Once it shows the local URL, choose
**Desktop chat** at the top and paste the newly printed launch token into
Connect. Keep your passphrase in the terminal. Stop the server
with Ctrl+C in its terminal. Closing the dashboard leaves sessions running.

Choose Local AI, Documents or Memory below the conversation. Press Enter
to send or Shift+Enter to add a line. Stop cancels the pending reply and
keeps your draft. If saving was on, check Saved chats before retrying a
stopped request. The server may have finished saving it.

Chats are temporary by default. To keep a conversation, select **Save this
chat on this laptop** before the first message. Completed exchanges go into
the same encrypted local history used by the browser. **New chat** clears
the current view and draft and starts a temporary chat.

Choose **Saved chats** to refresh the list, select a title and choose **Open**.
The newest conversation appears first. If another session has changed a chat,
copy your draft before reopening. To remove the open conversation, choose
**Delete current chat** and confirm. Existing backups can retain older copies.

Disconnect clears this window and its token. The desktop view clears after
five minutes of inactivity. Saved chats remain available after signing in
again. Restart the local server if the token expires.

### Desktop voice

After an upgrade, close and reopen Solace Desktop to reload the speech engine.
In Desktop chat, expand **Voice and appearance**. Start with Heart, Conversational
and Normal. Select **Preview** to hear a greeting, a question and a pause.
Try Michael for a lower voice or Emma for British English. Calm adds space
between sentences. Lively increases the pace. Paper, Mist and Night change
the chat window. Preferences save automatically in desktop-preferences.json.

The five neural voices run locally with Kokoro. The first words can take a
few seconds. The voice environment uses .voice\Scripts\python.exe with
kokoro-onnx and onnxruntime packages, plus the two files in speech-models.
Keep these when moving or restoring Solace. Windows is a separate fallback
with fixed voice settings. Browser voice settings are independent.

Connect to Desktop chat and select a source. Use **Dictate** and wait for
Listening. Speak one US English question, then pause. Check the draft before
pressing Enter. **Read latest** speaks the last answer. **Read replies**
automatically speaks new answers while chat is active.

For **Hands-free**, clear the draft, check whether saving is enabled and
confirm in a private space. Nearby speech may be sent automatically. The
microphone turns off during the reply and resumes after playback. Silence
or an unrecognized phrase ends the cycle. Press Escape, select **Stop voice**
or switch windows to stop voice. Already sent requests may still complete.

Desktop chat uses the Windows default input and output devices and installed
US English recognizer. If needed, check Windows microphone access for desktop
apps. Try "What is four plus five?" with Dictate before using Hands-free.
Choose **Open browser** for the wake phrase and browser voice settings.

### Faster local conversations

Desktop chat displays Local AI replies as they arrive. The writing preview
is provisional. Only a completed reply goes into the conversation and
automatic playback. Stop removes the preview and keeps the draft. For a
saved chat, check history before retrying a request near completion.

Neural speech reuses a local model while connected. Hands-free begins
loading it during listening. Read replies can load it while the model
answers. The first playback may take longer. Disconnect or close the
chat window to release the voice process. After upgrading, exit the
dashboard completely and restart the local server before reconnecting.

### Long chats and recovery

Desktop chat shows up to 25 exchanges per page. Use Earlier, Later or
Latest to navigate. Sending a message returns to the latest page. Paging
does not delete any messages or change how much context the model uses.

Session checks and saved chat reads retry up to twice after temporary
connection or service failures. The desktop does not automatically resend
messages or repeat deletions. If a saved reply or deletion is interrupted,
refresh Saved chats before trying again. An interrupted reply leaves the
draft available while signed in. Session expiry clears the private view
and any draft, so reconnect using the new token after restarting the server.

If speech stops unexpectedly, select Read latest to retry playback.
Hands-free must be started again after a voice failure.

### Everyday answers

The personal local server uses personal_api.py for both desktop and browser
chat. Simple questions default to short spoken answers. Ask for a detailed
explanation when you want the steps. The terminal has its own learning
settings. In Desktop chat a wait indicator appears after five seconds.
Document citations stay visible while spoken answers skip the numbered
references and the final source list. Check the original passage for
important details. The model can still make mistakes.

### Personal follow-ups in Memory

Select **Memory** in a connected chat. If you have a saved preference
called favorite_tea, ask "What is my favorite tea?" Then try "What would
go well with it?" or "What was it again?" A clear lookup reads the current
note directly. A related suggestion uses the local model and may vary.
Use the full preference name when several notes might match.

Solace looks back through up to four recent Memory exchanges in this chat.
It uses earlier questions to identify the topic and checks the saved note
again. Start a new chat or name the next topic to change context. Previously
saved transcripts are separate and may still display old answers.
Memory mode does not create new facts. To review or edit saved preferences,
use /memories, /remember key=value or /forget key in the AI terminal.

### Checking facts and calculations

The desktop and browser use a local calculator for explicit two-number
expressions such as "128 * 47" or "17.5% of 240". Long word problems and
multi-step expressions still use the language model.

For Documents and Memory, the server waits for the complete reply before
showing it. It checks passage references in document answers and compares
numbers, weekdays and selected month names with the retrieved text.
If a check fails, review the sources or ask a narrower question.
These checks can miss incorrect relationships or names, and can reject
valid paraphrases, conversions and calculations. They do not verify every
claim. Ordinary Local AI answers have no source verification.

**AI terminal** opens a separate session that can send questions to Gemini.
Use /local for local chat. Close other sessions before using **Backup and recovery**.
The dashboard tracks only terminals it started during this run. **Document folder**
opens the workspace. Use /index followed by the filename in the AI terminal
to make a document searchable.

Open **Solace Home** for the laptop menu. Choose 3 to check installed
components, then 1 for local web chat or 2 for the AI terminal.
Use one session at a time. Keep your passphrase and launch token private.

## First laptop session

### Local backup and recovery

Close other Solace sessions, choose 7, type backup and sign in privately.
Check the list of skipped databases and the final recovery result. Each run
keeps new encrypted manual copies in the installed data folder. The recovery
test opens recognized backups in temporary folders and leaves live files alone.
Older damaged backups can also cause the test to fail. See STORAGE.md.

These copies depend on your Windows profile and computer. They cannot cover
drive loss. Keep a separate secure copy of the stopped installation including
owner.auth, settings and workspace originals. Manual copies accumulate and
can retain deleted information.

### Voice and desktop

Choose 6 in Solace Home to check Windows speech and Calculator availability.
Choose V for a guided browser test or D for the standalone desktop console.
The initial checks generate audio in memory and leave the microphone off.
For D, use /open calculator and approve the prompt if the target is correct.
Verify that Calculator opens, then type exit in the console.

In local web chat, connect as described below. Try Local with "What is
12 plus 7?" and Documents with "How do I load my saved reply style?"
For voice, select the microphone, allow access and say a short phrase.
Review the draft before sending. Try reading the answer aloud using the
playback control. Hands-free mode automatically sends recognized speech.

In the AI terminal, run /diagnostics, /permissions and /apps to review
your setup before requesting desktop actions. Try /learn on followed by
/local Explain gravity briefly. Type exit when finished.

## Local web chat

Double-click **Start Solace** in this folder to open the private owner terminal.
The shortcut uses the Windows x64 0.20.5-rc1 build in the adjacent subfolder.
It uses a fresh local data directory, separate from the development checkout.

1. Start Ollama on the laptop if it is stopped. The default chat model is qwen2.5:3b.
2. On first launch only, enter and confirm a unique owner passphrase of at least
   15 characters in the private terminal. Save it in your password manager.
   Nothing is displayed as you type. Enter it once more at the sign-in prompt.
3. Keep the terminal open. Visit http://127.0.0.1:8000/ in a browser on this laptop.
4. Choose Connect and enter the private launch token from this terminal.
   Never paste the owner passphrase into the browser. Keep tokens out of chat.
5. Choose Local and send a harmless question, such as "What is 3 + 4?"
   Temporary chat is the default. Enable saving before starting a new chat if desired.
6. Stop the server with Ctrl+C in its terminal when finished. Disconnect only
   clears the tab. If the five-minute idle lock expires, stop the old server
   and relaunch for a fresh token. Avoid running two copies at once.

Keep the installation private. This local web launch needs no Gemini key.
Gemini is configured for the separate terminal shortcut. See API.md,
AUTH.md and STORAGE.md inside the installed folder before using personal data.
Back up the owner file and preserve the Windows profile. A database backup
alone does not contain the owner identity. There is no passphrase reset.


## Gemini and local AI terminal

Double-click Solace AI Terminal in this folder. Sign in with your existing
owner passphrase. General terminal questions can go to Google Gemini and
use quota. Use /local before a question to choose local chat. Use stats
to inspect routing and usage to see Gemini request counts. Type exit to quit.
Avoid sharing private details in general questions. Use the terminal
shortcut instead of running main.py directly so the key is loaded privately.

Start Solace remains the local web launcher. It does not enable Gemini in
the web chat. The local service must have Ollama running. The personal
installation uses qwen2.5:3b for text, nomic-embed-text for embeddings,
moondream for vision and gemini-3.5-flash-lite for cloud chat.

The terminal reads gemini.dpapi under your Windows account. Protect this
file and the Windows profile. Programs running as you can decrypt the key.
The original development configuration is unchanged. Rotating the key
requires updating this encrypted copy too. The installed .env stores only
non-secret settings. Keep these launchers with the matching release folder.

## Personal preferences and quick-start guide

Open Solace Personal Setup to apply the short conversational style and index
Solace-Quickstart.md. Sign in using your existing owner passphrase. The
setup does not request personal facts. Leave the guide in workspace for
retrieval. The setup checks the original guide before indexing it. Use
the normal /index command if you edit your copy later.

In a new Solace AI Terminal session, type these one at a time:

    /learn on
    /learn profile
    /local What is a solar eclipse?
    /search-docs reply style
    /ask-docs What exact command loads my saved style?

The style requests one or two sentences, short paragraphs and few examples.
It applies only to explicit foreground /local questions while learning is on.
It does not change Gemini, web chat or document answer styles. You can
adjust the saved profile using /learn longer or /learn examples after a
local answer, followed by /learn save. Use /learn off to stop using it.

For web chat, choose Documents and ask about the guide. A keyword-only
index can be upgraded by starting Ollama and running the terminal command
/index Solace-Quickstart.md. Remove the index entry with
/unindex Solace-Quickstart.md. The original guide stays in workspace.

## Pair a phone

Use a trusted private Wi-Fi network. The phone needs Python 3.10 or newer
and a terminal with hidden input. This is a terminal client, not a web link.

1. Copy only Phone-Transfer\phone_client.py to the phone by a trusted method.
   Keep the laptop installation, personal data and gemini.dpapi on the laptop.
2. On the phone, run python3 phone_client.py in the file's folder. Wait at
   the hidden pairing-code prompt. Check the phone's Wi-Fi IPv4 address.
3. On the laptop, open Pair Solace Phone. Verify the network, type yes,
   enter that phone address and sign in with your owner passphrase.
4. Use an offline QR text reader to transfer the pairing code privately.
   Paste it at the phone prompt. Never put it in a URL, shell argument or chat.
   Clear the scanner and clipboard history.
5. Try /time, then a local chat question. Type /quit on the phone and press
   Ctrl+C on the laptop. The five-minute sharing window starts after login.
   The phone client alone cannot end server access. Restart pairing for a new code.

Only time and local chat are enabled. The regular web launcher stays on the
laptop. For connection issues check the phone IP, Wi-Fi client isolation
and the network profile. Do not disable Windows Firewall or forward port 8443.
See API.md in the installed folder for details.
