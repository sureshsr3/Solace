# Solace laptop acceptance

**16 December 2026 · Phase 23.6 · Automated checks passed**

The personal Windows installation is ready for a hands-on laptop trial.
Personal sign-in, physical audio and real app control still need owner testing.
Phone access and automatic Windows startup were off at inspection.

## Results

| Check | Observed result |
| --- | --- |
| Base release | 0.20.5-rc1, Git e902433. All 200 installed release files matched the verified ZIP. |
| Packaged tests | 548 Python and 9 JavaScript tests passed. |
| Local services | Configuration, dependency, Ollama and terminal configuration checks passed. No live Gemini prompt was sent. |
| Recovery and load | Live local recovery, cache and retrieval stress checks passed. A 100-exchange desktop simulation had no duplicate sends or deletes. |
| Voice and browser | Edge keyboard and simulated voice tests passed. Synthetic desktop dictation, playback, hands-free and speech worker recovery passed. |
| Desktop | Dashboard checks, all six shortcut targets and six chat layouts passed. |
| Answer quality | Eight offline checks and 11 everyday questions passed. A fabricated price was withheld from streaming and history. Model results can vary. |
| Memory and history | Temporary owner tests covered context separation, corrections, deletion, saving, reopening and conflicting updates. |
| Backup | A separate disposable-owner drill verified two backup files, detected simulated corruption and preserved the original test databases. |

The release checksum covers packaged files. The personal desktop additions,
speech models, installed dependencies, settings and user data are separate.
The automated tests do not establish continuous multi-day reliability or
prove that every answer is accurate. The layout and personal backup tests
ran separately and are included in the repeatable runner below.

## Fixes during acceptance

- Small chat windows use more compact controls so a six-line draft and
  expanded speech settings leave the transcript visible.
- The automated device check now fails if US English recognition, speech
  synthesis or Calculator discovery is unavailable. The interactive guide
  shows warnings so the other checks can continue.

## Owner trial

1. Exit the dashboard completely, reopen Solace Desktop and choose Start local
   chat. Sign in privately and use the fresh token in Desktop chat.
2. In a temporary chat, ask a question and a follow-up. Check that the reply
   is readable with voice settings expanded at your preferred window size.
3. Select Preview, listen for natural speech, then use Dictate in a quiet
   room. Review the draft before sending. Try Read latest and Escape.
4. Stop the local server with Ctrl+C. In Solace Home choose 6, then D.
   Review and confirm /open calculator, verify it opens and type exit.
5. With other sessions closed, use Solace Home option 7 to create and
   verify personal backups. Review the skipped databases. Keep an independent
   secure copy of the stopped installation for drive failure.

Keep passphrases, launch tokens and private transcripts out of issue reports.
Use START-HERE.md for full setup and recovery instructions.

## Repeat the automated checks

Run from the Solace folder in PowerShell with Ollama available. This uses
temporary accounts, local AI, headless Edge and synthetic audio. It can
take several minutes and use significant CPU and memory.

~~~powershell
.\Solace-0.20.5-rc1-win-x64\.venv\Scripts\python.exe -I accept_laptop.py
~~~

Archive verification and shortcut inspection are separate from this runner.
