# Solace report plugins

Each plugin defines one skill that groups existing read-only reports. In the signed-in `main.py` terminal, inspect the skill, enable it and run it by name.

~~~text
/plugins list
/plugins show health
/plugins enable health
/skill health
/plugins disable health
~~~

The bundled `health` skill reports resource usage, service recovery and cache statistics. The `workload` skill lists tasks and active schedules. To try it, enter `/plugins enable workload` and then `/skill workload`.

Enabling a plugin does not run it. Reset, lock and exit end the current session's approvals. If a plugin disappears, becomes invalid or changes its report list, Solace disables it when the change is detected. Review the new list before enabling it again.

## Select a skill by asking a question

Start local Ollama with `qwen2.5:3b` installed. Enable the skills you want Solace to consider, then use `/skill auto` in the signed-in terminal.

~~~text
/plugins enable health
/plugins enable workload
/skill auto How much RAM and CPU is Solace using?
/skill auto Which background jobs are scheduled?
/skill auto Show CPU usage and background task status
~~~

The local model gets the question and the fixed report categories. It receives no report results, custom skill IDs or chat history. Solace looks for the fewest enabled skills that cover every category the model identified. Among those combinations, it prefers the fewest distinct reports. If there is a tie, Solace offers up to three choices and waits for a direct command. If any category is missing, no reports run.

Check the proposed skill and full report list before approving. A skill may include more reports than your question requires. Classification can be wrong, and a filter for action verbs may also reject some read-only questions. Direct skill selection works without Ollama. Automatic routing never enables plugins or changes tasks.

## Skill performance and adaptive routing

Use the following commands in the signed-in terminal.

~~~text
/plugins stats
/plugins adaptive on
/plugins adaptive off
/plugins clear-stats
~~~

Solace keeps the last 20 runs for each of the 64 most recently used skill plans in session memory. Each plan includes the ordered skill IDs and their report lists. A chain counts as one run. Timings cover report handlers and exclude model classification and approval time. The median uses successful runs. Handler failures count against reliability. Denials, cancellations and session locks do not count as runs. Statistics exclude questions, report contents and error details.

Adaptive routing starts off. When enabled, it can break a tie between two or three equally suitable plans only after each has at least three runs. The leading plan needs at least 80% success. Solace recommends it if its success rate leads by at least 10 percentage points. For equal success rates, the fastest plan must beat the runner-up by at least 20% and 1 ms. Otherwise, you choose manually. The approval prompt shows the reason and full report list.

Direct commands always follow your selection. Turning adaptive routing off retains statistics. Clearing statistics leaves the current routing mode unchanged. Reset, lock and exit discard both. Editing or deleting a skill through the terminal removes statistics for its plans.

## Combine skills directly

With both bundled skills enabled, run this command to see system health and task activity together without calling the model.

~~~text
/skill chain health workload
~~~

Provide two to six distinct enabled IDs in the order you want. Solace combines their report lists in that order and runs each report once, at its first occurrence. Reports are independent. Output from one report never becomes input to another.

One approval covers the displayed plan. Solace rechecks every selected manifest and verifies report permissions before starting. A changed skill or denied report stops the chain. If a report fails during execution, Solace stops and withholds the partial output.

## Create and manage a skill in the terminal

Choose a new ID and one to four reports from the table below. The following example creates a skill, runs it, then changes the reports and runs the updated version.

~~~text
/plugins create overview /resources /tasks
/plugins show overview
/plugins enable overview
/skill overview
/plugins edit overview /tasks /schedules
/plugins enable overview
/skill overview
~~~

Review the file name and reports before confirming each change. Creation requires an unused name. Editing replaces the entire report list and disables the skill until you enable it again. Solace checks the file again after approval and stops if it detects a change. Files persist across restarts, while activation lasts for one session.

Use `/plugins disable overview` to turn off the skill and keep its file. To remove the active file and retain its history, enter `/plugins delete overview` and confirm. The terminal protects the bundled `health` and `workload` skills. Other valid manifests, including ones you wrote by hand, can be edited or deleted. Repair malformed files manually.

## Back up and restore a custom skill

Use the skill ID and a revision number from its history. The following example assumes you created and edited `overview` above and want its first revision.

~~~text
/plugins backup overview
/plugins history overview
/plugins rollback overview 1
/plugins show overview
/plugins enable overview
~~~

History shows the newest revision first, its UTC timestamp and its reports. Each skill keeps up to 20 revisions. Consecutive identical files share a revision number. These numbers are independent of the manifest's JSON format version.

Solace records terminal saves and backs up the active file before an edit, deletion or rollback. Use `backup` after manual edits. If the pre-change backup fails, the active file stays unchanged. If an update to history fails after the file was written, retry the backup as prompted.

Rollback checks the current report policy, previews the change and requires confirmation. It restores the exact file bytes and leaves the skill disabled. The same command can recreate a deleted skill. Reusing a name continues its existing history. Solace refuses to overwrite an invalid file.

The active JSON files remain readable in `plugins`. Revision history is encrypted in `data/skills.db` under the Windows profile and is included in vault verification and backup. Keep a separate vault backup if you need protection against disk loss.

## Create a skill by hand

Save this UTF-8 example as `plugins/overview.json` in the project folder.

~~~json
{
  "version": 1,
  "reports": ["/resources", "/tasks"]
}
~~~

Use `/plugins list` to discover the file without restarting. Then enter `/plugins enable overview` and `/skill overview`.

The filename before `.json` is the skill ID. Start with a lowercase ASCII letter and use up to 32 lowercase letters, digits or hyphens. Use a regular file of at most 4,096 bytes. Version 1 accepts exactly the two fields shown above. Choose one to four distinct entries from the following reports in the order you want them displayed.

| Report | Information |
| --- | --- |
| `/resources` | CPU, memory and queue statistics |
| `/recovery` | Service health and retries |
| `/cache` | Session cache statistics |
| `/tasks` | Task IDs and status |
| `/schedules` | Active schedules |
| `/permissions` | Current permission policy |

The host checks the entire report list before starting. Plugin files cannot supply arguments, executable code or nested skill calls. Skills are available only through the terminal. They are excluded from model tools and background jobs. Report text remains visible in terminal scrollback.
