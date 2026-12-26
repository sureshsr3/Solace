import sys
import security_audit as audit
import recovery
import diagnostics
import vault_backups
import error_tracking
import configuration
import desktop
import skill_registry
import agent_context
import agent_team
import vision
import team_memory
import visual_memory
import missions
from session_cache import CURRENT, SessionCache, using_cache
from resource_monitor import ResourceMonitor, using_monitor
from auth import Locked, authenticate, session, terminal_input, on_idle
from background import Tasks
from agent import Agent
from document_rag import DocumentIndex
from router import RequestRouter
from memory import Memory
import memory_maintenance
from memory_extraction import Proposal, propose
from semantic_memory import SemanticMemory
from permissions import COMMANDS, authorize_command, approve_suggestion, describe



def main(action=None):
    while True:
        identity = authenticate(action)
        if identity is None:
            return
        try:
            with session(identity):
                run_assistant(identity[0].path.parent / "tasks.db")
                return
        except Locked:
            print("Session locked. Saved jobs will resume after login.")


def run_assistant(queue_path=None):
    backup_day = vault_backups.run_daily(queue_path.parent) if queue_path is not None else None
    assistant = Agent()
    memory = Memory()
    cache = SessionCache()
    monitor = ResourceMonitor()
    with using_cache(cache), using_monitor(monitor):
        tasks = Tasks(memory)

        def cleanup():
            cache.clear(close=True)
            tasks.close()
            monitor.close()

        try:
            monitor.start()
            if queue_path is not None:
                tasks.resume(queue_path)
            with on_idle(cleanup):
                command_loop(assistant, memory, tasks, backup_day=backup_day)
        finally:
            cleanup()


def command_loop(assistant, memory, tasks, *, backup_day=None):
    semantic = SemanticMemory(memory)
    router = RequestRouter(assistant, semantic)
    documents = None
    registry = skill_registry.Registry(tasks)


    print("Personal AI Assistant v0.2")
    print("Type 'exit' to quit.")
    print("Type '/lock' to lock now. Idle prompts lock after 5 minutes.")
    print("Type 'reset' to clear conversation history and cached results.")
    print("Type '/cache' for cache statistics or '/clear-cache' to discard cached results.")
    print("Type '/recovery' to view service cooldowns and retry counts.")
    print("Type '/diagnostics' to check local readiness.")
    print("Type '/resources' for CPU, RAM, queue status and service latency.")
    print("Type 'usage' to view API consumption.")
    print("Type '/local <question>' for offline AI.")
    print("Saved reminders: /remind save in 10m <text>. Windows alerts: /remind desktop on or off.")
    print("Session reminders: /remind in 10m <text>, every 1h <text>, after <task ID> <text> or list.")
    print("Suggestion feedback: /suggest more <topic>, less <topic>, profile, save or forget.")
    print(skill_registry.USAGE)
    print("Local answer preferences: /learn on, /learn analytics, /learn recommend, /learn adaptive on or /learn help.")
    print("Local corrections: /learn mistake, /learn correct <answer> or /learn issues.")
    print("Local suggestions: /suggest list, on, off, dismiss <topic> or restore.")
    print("Session rules: /rules list, add, test, remove or clear. Example: /rules add failed /local 2 resources")
    print("Task notices: /events on, failures, list, clear or off (default).")
    print("Background: /async /local <question>, /tasks, /result <id>, /cancel <id>")
    print("Save across restarts: /persist /local <question>, /forget-task <id>")
    print("Schedule: /schedule in 10m high /local <question>, /schedules, /priority <id> low")
    print("Type 'stats' to view routing statistics.")
    print("Type '/permissions' to view the active permission policy.")
    print("Desktop: /apps, /find-app browser, or type 'Open Chrome' to request a launch.")
    print("Windows: /windows, /switch, /minimize, /maximize or /restore with an app name or window ID.")
    print("Input: /type <id> <text>, /shortcut <id> find, /move <id> X Y, /click <id> X Y")
    print("Read a window: /ocr <app or ID> for text, /inspect <app or ID> for controls.")
    print("Plan: /plan maximize chrome -> /inspect chrome")
    print("Templates: /workflow list, save, show, run or delete")
    print(desktop.browser_control.USAGE)
    print(desktop.research_memory.USAGE)
    print("AI plan: /ai-plan Maximize Chrome and list its controls")
    print("Window goal: /goal Maximize Chrome and minimize Notepad")
    print(desktop.tool_agent.USAGE)
    print(agent_context.USAGE)
    print(agent_team.USAGE)
    print(vision.USAGE)
    print(vision.SCREEN_USAGE)
    print(visual_memory.USAGE)
    print(missions.USAGE)
    print("Controls: /activate <app key or window ID> <label or @control ID>")
    print("Type '/errors' to review the latest 20 tracked errors.")
    print("Type '/audit' to view the latest 20 security events.")
    print("Type '/remember key=value' to save memory.")
    print("Try 'I recently started learning Python.' Reply yes to save or no to skip.")
    print("Type '/recall key' to retrieve memory.")
    print(memory_maintenance.USAGE)
    print("Type '/memories' to list memory keys.")
    print("Type '/forget key' to remove memory.")
    print("Ask about your saved preferences directly, or use '/ask-memory <question>'.")
    print("Type '/semantic <query>' for semantic search.")
    print("Type '/hybrid <query>' for reranked keyword and semantic search.")
    print("Documents: /index <workspace filename>, /docs, /unindex <filename>")
    print("Use /search-docs <query> for excerpts or /ask-docs <question> for a local answer.")




    pending = None
    while True:

        try:
            if backup_day and backup_day != vault_backups.today():
                backup_day = vault_backups.run_daily(memory.db_path.parent)
            if pending is None:
                notices = tasks.notices()
                if isinstance(notices, str) and notices:
                    print(notices)
            user_input = terminal_input("\nYou: ").strip()

        except (KeyboardInterrupt, EOFError):
            print("\nAssistant: Goodbye!")
            break

        proposal, pending = pending, None
        if proposal is not None:
            reply = user_input.casefold().rstrip(".!")
            if approve_suggestion(user_input):
                audit.record("memory.permission", "allowed")
                try:
                    memory.remember(proposal.key, proposal.value, expected=proposal.previous)
                    print("Memory saved locally.")
                except Exception as error:
                    print("Memory not saved.", error_tracking.message("memory", error))
                continue
            audit.record("memory.permission", "denied")
            print("Memory not saved.")
            if reply in {"no", "n", "cancel", "skip"}:
                continue

        if user_input.lower() == "exit":
            print("Assistant: Goodbye!")
            break

        if user_input.lower() == "reset":
            assistant.reset()
            registry.clear()
            router.learning.reset()
            tasks.command("/events", "clear")
            tasks.command("/rules", "clear")
            tasks.command("/suggest", "off")
            tasks.command("/remind", "clear")
            agent_context.clear()
            team_memory.clear()
            visual_memory.clear()
            CURRENT.get().clear()
            print("Conversation and cache cleared.")
            continue

        if user_input.lower() == "usage":

            usage = assistant.provider.get_usage()

            print("\n--- API Usage ---")

            for key, value in usage.items():
                print(f"{key}: {value}")

            continue

        if user_input.lower() == "stats":

            print("\n--- Routing Statistics ---")

            for key, value in router.get_stats().items():
                print(f"{key}: {value}")

            continue
        
        if not user_input:
            continue


        try:

            user_input = desktop.normalize_request(user_input)
            command = user_input.split(maxsplit=1)[0].lower()
            if command.startswith("/"):
                parts = user_input.split(maxsplit=1)
                argument = parts[1] if len(parts) == 2 else ""
                error = authorize_command(command, argument)
                audit.record("command", "denied" if error else "allowed",
                             command if command in COMMANDS else "unknown")
                if error:
                    print(error)
                    continue
                user_input = command + (" " + argument if argument else "")
                if command == "/maintain":
                    print(memory_maintenance.command(memory, argument))
                    continue
                if command == "/learn":
                    print(router.learning.command(argument))
                    continue
                if command in {"/plugins", "/skill"}:
                    print(registry.command(command, argument))
                    continue
                if command in desktop.COMMANDS:
                    print(desktop.command(command, argument))
                    continue
                if command == "/diagnostics":
                    print(diagnostics.report(memory))
                    continue
                if command == "/resources":
                    print(tasks.resource_report())
                    continue
                if command == "/recovery":
                    print(recovery.report())
                    continue
                if command == "/cache":
                    print(CURRENT.get().report())
                    continue
                if command == "/clear-cache":
                    CURRENT.get().clear()
                    print("Cached results cleared.")
                    continue
                if command in {"/suggest", "/remind", "/rules", "/events", "/mission", "/async", "/persist", "/tasks", "/result", "/cancel", "/forget-task",
                               "/schedule", "/schedules", "/priority"}:
                    print(tasks.command(command, argument))
                    continue
                if command == "/errors":
                    print(error_tracking.report())
                    continue
                if command == "/audit":
                    print(audit.report())
                    continue
                if command == "/permissions":
                    print(describe())
                    continue
            if command in {"/docs", "/index", "/unindex", "/search-docs", "/ask-docs"}:
                if documents is None:
                    documents = DocumentIndex()
                print(documents.command(user_input, router.local))
                continue

            candidate = propose(user_input, memory)
            if isinstance(candidate, Proposal):
                pending = candidate
                print("Assistant:", pending.prompt())
                continue
            if candidate is not None:
                print("Assistant:", candidate)
                continue

            if user_input.startswith("/remember "):

                content = user_input[10:]

                key, separator, value = content.partition("=")

                if not separator:
                    print("Usage: /remember key=value")
                    continue

                memory.remember(key, value)

                print("Memory saved locally.")
                continue

            if user_input.startswith("/recall "):

                key = user_input[8:].strip()
                value = memory.recall(key)

                if value is not None:
                    print("Memory:", ascii(value))
                else:
                    print("Memory not found.")

                continue

            if user_input == "/memories":

                keys = memory.list_keys()

                if not keys:
                    print("No saved memories.")

                for key in keys:
                    print(key)

                continue

            if user_input.startswith("/forget "):

                key = user_input[8:].strip()

                if memory.forget(key):
                    print("Memory removed.")
                else:
                    print("Memory not found.")

                continue
            if user_input.startswith(("/semantic ", "/hybrid ")):

                command, question = user_input.split(" ", 1)
                hybrid = command == "/hybrid"

                results = semantic.retrieve(question, hybrid=hybrid)

                if not results:
                    print("No relevant memories found.")

                for item in results:

                    details = f"{item['score']:.3f}"
                    if hybrid:
                        score = item["semantic_score"]
                        label = "offline" if score is None else f"{score:.3f}"
                        details = (
                            f"rank={item['rank_score']:.3f} | hybrid={details} | "
                            f"field={item['field_score']:.3f} | semantic={label} | "
                            f"keyword={item['keyword_score']:.3f}"
                        )
                    print(f"{details} | {ascii(item['text'])}")

                continue

        except Exception as error:
            print(error_tracking.message("terminal", error))
            continue

        
        try:
            answer = router.run(user_input)
            print(f"\nAssistant: {answer}")

        except Exception as error:
            print(error_tracking.message("router", error))


if __name__ == "__main__":
    audit.start()
    if len(sys.argv) > 2:
        raise SystemExit("Usage: python main.py [--setup | --change-password]")
    if len(sys.argv) == 1:
        configuration.preflight(cloud=True)
    main(sys.argv[1] if len(sys.argv) == 2 else None)
