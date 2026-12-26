# Learning from local answer feedback

In the signed-in `main.py` terminal, start Ollama and enable feedback. Rate the latest successful `/local` answer to adjust future answers.

~~~text
/learn on
/local How do solar panels work?
/learn shorter
/learn examples
/learn profile
/local How does a battery store energy?
/learn save
~~~

Each dimension accepts one vote per answer. More votes across answers strengthen a preference up to two steps in either direction. Opposite votes move the score back toward zero. The profile shows current and saved scores.

| Dimension | Lower score | Higher score |
| --- | --- | --- |
| Length | `/learn shorter` | `/learn longer` |
| Examples | `/learn fewer-examples` | `/learn examples` |
| Format | `/learn prose` | `/learn steps` |

Use `/learn undo` to reverse the last vote before the next chat request. You can then rate that dimension again. Undo affects the current session. Save again to update an already saved profile.

## Compare answer styles

After each successful foreground `/local` answer, rate it once with `/learn helpful` or `/learn unhelpful`. The rating belongs to the style settings used for that answer, even if you have already voted to change the next answer's style. Use `/learn undo` to correct a rating before the next chat request.

~~~text
/learn on
/local What is an eclipse?
/learn helpful
/learn shorter
/local Why does the Moon have phases?
/learn unhelpful
/learn ratings
/learn save
~~~

Each row in `/learn ratings` shows the three style scores, the number of helpful votes, the total rated answers and the helpful percentage. The current marker identifies the settings for the next answer. The ratings summarize your feedback. Different questions and small samples can affect percentages. Ratings alone never change your preferences.

## Adapt answers using historical ratings

Use these commands after rating several answers in different styles. You can preview the recommendation before turning it on.

~~~text
/learn on
/learn ratings
/learn recommend
/learn adaptive on
/local What is a prime number?
/learn helpful
/learn adaptive off
~~~

Solace compares the current manual settings with previously rated combinations of length, examples and format. Rate at least three answers with your manual settings and three with another style. To collect ratings for another combination, vote on a dimension after an answer and rate the next answers. Saved ratings load with `/learn on`. New votes count immediately.

Only combinations with at least three ratings qualify. Solace ranks them by adding one helpful and one unhelpful vote to each total to reduce the influence of small samples. A winner needs at least 70% helpful votes before adjustment and a lead of at least 10 percentage points over the runner-up after adjustment. Otherwise Solace uses the manual settings. These thresholds are heuristics. The scores measure your feedback across different questions and do not establish which style caused a better answer.

While adaptive mode is on, `/learn profile` shows manual scores and the recommendation. The current marker under `/learn ratings` shows the style for the next answer. A manual vote such as `/learn shorter` adjusts the last answer's settings and switches adaptation off. Undo restores the previous manual settings and leaves adaptation off.

Adaptive mode starts off each session. Saving keeps manual settings and rating totals. Automatic selections do not overwrite manual settings. Turn adaptation off at any time to return to manual settings.

## Evaluate local answer quality

After enabling learning, rate answers as you go and check the report at any time.

```text
/learn on
/local What is 3 + 4?
/learn helpful
/learn analytics
/learn save
```

The report counts delivered model answers (including cache hits), correction
matches, withheld replies and service failures separately. Replies can be
withheld for empty output, repeated mistakes or arithmetic mismatches.
Numeric checks cover only supported integer arithmetic with a parseable
numeric answer. A sentence like “3 + 4 equals 7” can leave this metric at
“no data”. User flags are counted separately.

Rating coverage measures how many delivered model answers you rated.
Helpfulness measures the share of those ratings marked helpful. An answer
counts as adapted only when adaptation changed the manual style. Undoing
a rating updates the report.

The comparison uses saved ratings loaded at `/learn on`. Saving during the
session leaves that baseline fixed. With at least five ratings in each
period, the report shows the change in percentage points. A drop of ten
points or more prompts a style review. These figures describe feedback
and cannot establish factual accuracy or what caused a change.

Session counters clear when learning ends. Analytics stores no prompts
or answers. Use `/learn save` to keep ratings for future comparisons.

## Flag mistakes and supply corrections

After a foreground local answer, flag a mistake to bypass the answer cache on the next attempt. You can also supply a replacement directly. For example, if your fictional project is named Cedar and the model answers incorrectly, try the following.

~~~text
/learn on
/local What is my sample project label?
/learn mistake
/learn correct Cedar
/local What is my sample project label?
/learn issues
/learn save-corrections
~~~

When learning is on, a matching question returns your correction directly. Matching uses the exact question after trimming surrounding whitespace. Capitalization and punctuation matter. Corrections are user-provided text, displayed without executing commands or prompting the model. Rate model answers separately. A mistake report does not change style ratings.

Use `/learn issues` to see session failure counts, the current question ID and your active corrections. To remove one, use `/learn remove <ID>` with the displayed 12-character ID. Repeating `/learn correct` for the same question replaces the previous correction. Changes are session-only until you run `/learn save-corrections`, which replaces the stored correction list. It saves up to 50 question fingerprints and their replacement texts in the encrypted learning vault. Use non-sensitive questions and corrections of at most 500 printable characters. Privacy checks can miss sensitive information.

Solace counts empty responses and local service failures. It also checks simple two-integer addition, subtraction and multiplication when the response is a plain integer or “The answer is” followed by an integer. It shows the computed result on a mismatch. This check cannot verify general factual claims. For a flagged question, an identical repeated answer is withheld. The last 50 flagged questions are tracked by fingerprints during the session.

## Review and consolidate personal memories

Run `/maintain review` in the signed-in terminal to scan the personal facts used by `/recall` and memory retrieval. This local scan works independently of `/learn on`. It leaves the database unchanged and shows keys without their values. Use `/maintain review 2` for the next ten findings.

The review groups keys using word order, separators and known aliases. It lists standard keys used by automatic memory extraction first when possible. It flags matching values as duplicates and differing values as possible conflicts. A match is a suggestion to check the facts. Similar keys can refer to different things.

| Command | Effect after approval |
| --- | --- |
| `/maintain merge preferred_editor favorite-editor` | Keep `preferred_editor` and delete `favorite-editor` if both values match exactly. |
| `/maintain resolve preferred_editor preferred_ide` | Keep the first key and its value and delete the second key and its different value. |
| `/maintain refresh current_project` | Confirm the saved fact is current and update its timestamp without changing its value. |

Use keys from your own review. The first key survives. The removed key will no longer work with `/recall`. If the entries contain distinct information, decline the change. Check the full values and dates in the private terminal before approving. Solace rechecks the records immediately before writing and cancels the change if either record has changed.

Facts unchanged for 90 days appear for age review. Age alone does not establish that a fact is wrong. If it has changed, use `/remember key=value` with the corrected fact. No records expire automatically. This process leaves documents, chat history, ratings and answer corrections alone.

## Storage and scope

Learning starts off. Use `/learn on` to load any saved scores. The local model receives fixed writing preferences alongside its normal instructions. A specific request for another style takes priority. Results can vary. This feature does not retrain model weights.

Only explicit foreground `/local` questions use these preferences. They do not affect cloud chat, document or memory retrieval, background work, or skill selection. Changing the style changes the local answer cache key.

- `/learn save` writes the current dimension scores and aggregate rating counts by style to the encrypted `data/learning.db` vault. It leaves corrections unchanged. The learning vault excludes original questions, model answers and individual vote history.
- `/learn off`, conversation reset, lock and exit discard unsaved feedback. Use `/learn on` again to resume.
- `/learn forget` clears stored and current scores, rating totals and corrections and turns learning off. Existing vault backups are separate.
