"""Command-line entry point for Jarvis."""
import argparse
import json
import sys

from ..config import Settings
from .factory import create_agent


def approve(name, arguments):
    print(f"\nApproval required for {name}: {json.dumps(arguments, ensure_ascii=False)[:1200]}")
    return input("Execute? [y/N] ").strip().lower() == "y"


def main():
    agent = None
    parser = argparse.ArgumentParser(description="Local-first Windows assistant")
    parser.add_argument("--voice-model", help="Path to an installed Vosk speech model")
    parser.add_argument("--speak", action="store_true", help="Read responses aloud")
    parser.add_argument("--remember", action="store_true", help="Save text conversation history locally")
    parser.add_argument("--check", action="store_true", help="Show configuration and available tools")
    args = parser.parse_args()
    try:
        settings = Settings.load()
        if args.check:
            agent = create_agent(settings, approve)  # the full set, extras included
            tools = agent.tools
            agent.extras.shutdown()
            print(f"Provider: {settings.provider} | Model: {settings.model}")
            print(f"Workspace: {settings.workspace}")
            print("Tools: " + ", ".join(tools))
            return
        agent = create_agent(settings, approve)
        store = agent.store
        from ..voice.synthesis import use as use_voice
        use_voice(agent.extras.voice)
        stop = agent.stop
        if not stop.start_hotkey():
            print("Warning: global stop hotkey unavailable. Use Ctrl+C in the terminal.", file=sys.stderr)
        if args.remember:
            history = store.load()
            # Screen images are never persisted.
            if history:
                agent.messages.extend(history)
        print("Jarvis ready. Type /exit to quit. Ctrl+S stops execution when available.")
        while True:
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
                stop.event.clear()  # an earlier stop applies to the earlier request only
                stop.paused.clear()
                response = agent.run(request)
                print("Jarvis>", response)
                agent.extras.voice.last_heard, agent.extras.voice.last_reply = request, response
                if args.remember:
                    history = [m for m in agent.messages[1:] if isinstance(m.get("content"), str)
                               and not m.get("tool_calls") and m["role"] in {"user", "assistant"}]
                    store.save(history)
                if args.speak and not agent.extras.voice.muted:
                    from ..voice.synthesis import speak
                    speak(response, stop.event)
            except InterruptedError:
                print("Stopped.")
            except (RuntimeError, ValueError, OSError, ImportError) as exc:
                print(f"Error: {exc}", file=sys.stderr)
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
    except (RuntimeError, ValueError, OSError, ImportError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    finally:
        if agent is not None:
            agent.extras.shutdown()


if __name__ == "__main__":
    main()

