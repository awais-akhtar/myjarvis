"""Command-line entry point for Jarvis."""
import argparse
import json
import sys

from ..config import Settings
from ..models.gateway import Model
from .factory import build_tools, create_agent


def approve(name, arguments):
    print(f"\nApproval required for {name}: {json.dumps(arguments, ensure_ascii=False)[:1200]}")
    return input("Execute? [y/N] ").strip().lower() == "y"


def main():
    parser = argparse.ArgumentParser(description="Local-first Windows assistant")
    parser.add_argument("--voice-model", help="Path to an installed Vosk speech model")
    parser.add_argument("--speak", action="store_true", help="Read responses aloud")
    parser.add_argument("--remember", action="store_true", help="Save text conversation history locally")
    parser.add_argument("--check", action="store_true", help="Show configuration and available tools")
    args = parser.parse_args()
    try:
        settings = Settings.load()
        if args.check:
            tools = build_tools(settings, Model(settings))
            print(f"Provider: {settings.provider} | Model: {settings.model}")
            print(f"Workspace: {settings.workspace}")
            print("Tools: " + ", ".join(tools))
            return
        agent = create_agent(settings, approve)
        store = agent.store
        stop = agent.stop
        if not stop.start_hotkey():
            print("Warning: global stop hotkey unavailable. Use Ctrl+C in the terminal.", file=sys.stderr)
        if args.remember:
            history = store.load()
            # Screen images are never persisted.
            if history:
                agent.messages.extend(history)
        print("Jarvis ready. Type /exit to quit. Ctrl+S stops execution when available.")
        while not stop.event.is_set():
            try:
                if args.voice_model:
                    from ..voice.recognition import listen
                    request = listen(args.voice_model)
                else:
                    request = input("You> ").strip()
                if request == "/exit":
                    break
                if not request:
                    continue
                response = agent.run(request)
                print("Jarvis>", response)
                if args.remember:
                    history = [m for m in agent.messages[1:] if isinstance(m.get("content"), str)
                               and not m.get("tool_calls") and m["role"] in {"user", "assistant"}]
                    store.save(history)
                if args.speak:
                    from ..voice.synthesis import speak
                    speak(response, stop.event)
            except InterruptedError:
                break
            except (RuntimeError, ValueError, OSError, ImportError) as exc:
                print(f"Error: {exc}", file=sys.stderr)
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
    except (RuntimeError, ValueError, OSError, ImportError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()

