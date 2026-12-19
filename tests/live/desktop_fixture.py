"""Exercise Windows control against isolated, temporary test windows."""
import argparse
import contextlib
import json
import os
import subprocess
import tempfile
from pathlib import Path
from uuid import uuid4

from support import wait_for

from jarvis.tools import desktop
from jarvis.tools.control_session import ControlSession
from jarvis.tools.screen import ScreenSession

ROOT = Path(__file__).resolve().parents[2]


def find_window(title):
    return next((w["handle"] for w in desktop.list_windows() if w["title"] == title), None)


def target(session, handle, name, kind=None):
    observation = session.observe(handle, name)
    matches = [c for c in observation["controls"]
               if c["name"] == name and (not kind or c["type"] == kind)]
    if len(matches) != 1:
        raise AssertionError(f"Expected one {name} control, got {len(matches)}")
    return matches[0]["ref"]


def main():
    if os.name != "nt":
        raise SystemExit("This test requires an interactive Windows desktop.")
    parser = argparse.ArgumentParser()
    parser.add_argument("--vision", action="store_true", help="Also exercise local Qwen grounding")
    parser.add_argument("--agent", action="store_true", help="Run a bounded Qwen multi-step fixture task")
    parser.add_argument("--cross-window", action="store_true", help="Test a multi-window autonomous task")
    parser.add_argument("--model-cross-window", action="store_true",
                        help="Also test a free-form request, including deterministic routing")
    parser.add_argument("--generic-fields", action="store_true",
                        help="Verify quoted control names across windows")
    parser.add_argument("--selected-controls", action="store_true",
                        help="Verify local model control selection across windows")
    args = parser.parse_args()
    processes = []
    handles = []
    work = ROOT / ".jarvis"
    work.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=work) as temp:
        try:
            for index in range(2):
                title = f"Jarvis E2E {uuid4().hex[:8]} {index}"
                state = Path(temp) / f"state-{index}.json"
                proc = subprocess.Popen(
                    ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                     "-File", str(ROOT / "tests/live/fixtures/desktop_fixture.ps1"),
                     "-Title", title, "-StatePath", str(state)],
                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                    creationflags=subprocess.CREATE_NO_WINDOW)
                processes.append(proc)
                handles.append(wait_for(lambda title=title: find_window(title)))
            first, second = handles
            desktop.window_action(first, "focus")
            wait_for(lambda: desktop.active_window()["handle"] == first)
            desktop.window_action(second, "focus")
            wait_for(lambda: desktop.active_window()["handle"] == second)
            desktop.window_action(first, "focus")
            wait_for(lambda: desktop.active_window()["handle"] == first)
            print("PASS window switching", flush=True)

            controls = ControlSession()
            controls.act(target(controls, first, "Search", "Edit"), "set_text", "quarterly report")
            toggled = controls.act(target(controls, first, "Enabled", "CheckBox"), "toggle")
            assert toggled.get("state_verified") is True
            controls.act(target(controls, first, "Find", "Button"), "invoke")
            state = Path(temp) / "state-0.json"
            wait_for(state.exists)
            result = json.loads(state.read_text(encoding="utf-8-sig"))
            assert result["query"] == "quarterly report" and result["enabled"]
            assert result["result"] == "Found: quarterly report"
            print("PASS UI Automation text, toggle, invoke and state verification", flush=True)

            screen = ScreenSession(controls)
            snap = screen.capture()
            assert snap["width"] > 0 and snap["active_window"]["handle"] == first
            ref = target(controls, first, "Find", "Button")
            wrapper = controls.targets[ref].wrapper
            rect = wrapper.rectangle()
            x, y = (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2
            screen.click(snap["snapshot"], x, y, "Find")
            print("PASS screen capture and guarded coordinate click", flush=True)
            if args.vision:
                from jarvis.models.vision import VisionModel
                model = VisionModel()
                try:
                    snap = screen.capture()
                    screen.locate_click(snap["snapshot"], "Find", model.locate)
                    print("PASS local vision grounding and click", flush=True)
                finally:
                    model.close()
            model_flags = (args.agent, args.cross_window, args.model_cross_window,
                           args.generic_fields, args.selected_controls)
            if any(model_flags):
                from dataclasses import replace

                from jarvis.app.factory import create_agent
                from jarvis.config import Settings

                agent = create_agent(Settings.load(), lambda *_: False)
                tools = agent.tools
                allowed_handles = set(handles)
                trace = []

                def observe(handle, query=""):
                    trace.append(("observe", handle, query))
                    if handle not in allowed_handles:
                        raise ValueError("Only test windows may be observed")
                    return agent.controls.observe(handle, query)

                def act(handle, name, action, text=""):
                    trace.append(("act", handle, name, action))
                    action = {"click": "invoke", "type": "set_text"}.get(action, action)
                    allowed = {("Search", "set_text"), ("Find", "invoke"), ("Enabled", "toggle")}
                    if handle not in allowed_handles or (name, action) not in allowed:
                        raise ValueError("Action is outside the test fixture")
                    if action == "set_text" and text not in {"autonomous report", "second report"}:
                        raise ValueError("Unexpected test text")
                    return agent.controls.act_named(handle, name, action, text)

                def focus(handle, action):
                    if handle not in allowed_handles or action != "focus":
                        raise ValueError("Only test window focus is allowed")
                    return desktop.window_action(handle, action)

                agent.tools = {
                    "list_windows": replace(tools["list_windows"], function=lambda: [
                        w for w in desktop.list_windows() if w["handle"] in allowed_handles]),
                    "inspect_window": replace(tools["inspect_window"], function=observe),
                    "control_action": replace(tools["control_action"], function=act, approval=False),
                    "window_action": replace(tools["window_action"], function=focus, approval=False),
                    "verify_window_text": replace(tools["verify_window_text"],
                        function=lambda handle, text: agent.controls.verify_text(handle, text)
                        if handle in allowed_handles else {"error": "Outside test fixture"}),
                }
                execute = agent.execute

                def trace_execute(call):
                    result = execute(call)
                    summary = result.get("error", "ok") if isinstance(result, dict) else "ok"
                    trace.append(("tool", call.name, call.arguments, summary))
                    return result

                agent.execute = trace_execute
                state.unlink(missing_ok=True)
                try:
                    answer = agent.run(f"In test window handle {first}, set Search to 'autonomous report', "
                                       "click Find, and verify the result. Use the available tools.")
                    print("Agent trace:", trace, "Answer:", answer[:400], flush=True)
                    wait_for(state.exists)
                    result = json.loads(state.read_text(encoding="utf-8-sig"))
                    assert result["query"] == "autonomous report"
                    assert result["result"] == "Found: autonomous report"
                    print("PASS autonomous multi-step fixture task", flush=True)
                finally:
                    vision = getattr(agent.model, "_qwen", None)
                if args.cross_window:
                    agent.max_steps = 20
                    trace.clear()
                    state.unlink(missing_ok=True)
                    second_state = Path(temp) / "state-1.json"
                    second_state.unlink(missing_ok=True)
                    answer = agent.run(
                        f"Focus window {first}, set Search to 'autonomous report', click Find. "
                        f"Then focus window {second}, set Search to 'second report', click Find. "
                        "Verify both results.")
                    print("Cross-window trace:", trace, "Answer:", answer[:400], flush=True)
                    wait_for(state.exists)
                    wait_for(second_state.exists)
                    assert json.loads(state.read_text(encoding="utf-8-sig"))["query"] == "autonomous report"
                    assert json.loads(second_state.read_text(encoding="utf-8-sig"))["query"] == "second report"
                    print("PASS autonomous cross-window task", flush=True)
                if args.model_cross_window:
                    trace.clear()
                    state.unlink(missing_ok=True)
                    second_state = Path(temp) / "state-1.json"
                    second_state.unlink(missing_ok=True)
                    answer = agent.run(
                        f"Using the available tools, put 'autonomous report' in the Search field "
                        f"of window {first} and 'second report' in the Search field of window {second}. "
                        "Activate Find in each window and check both results.")
                    print("Free-form cross-window trace:", trace, "Answer:", answer[:400], flush=True)
                    wait_for(state.exists)
                    wait_for(second_state.exists)
                    assert json.loads(state.read_text(encoding="utf-8-sig"))["query"] == "autonomous report"
                    assert json.loads(second_state.read_text(encoding="utf-8-sig"))["query"] == "second report"
                    print("PASS free-form cross-window request", flush=True)
                if args.generic_fields:
                    trace.clear()
                    state.unlink(missing_ok=True)
                    second_state = Path(temp) / "state-1.json"
                    second_state.unlink(missing_ok=True)
                    answer = agent.run(
                        f"in window {first} set 'autonomous report' in 'Search' field "
                        "and click 'Find' and verify 'autonomous report'. "
                        f"in window {second} set 'second report' in 'Search' field "
                        "and click 'Find' and verify 'second report'.")
                    wait_for(state.exists)
                    wait_for(second_state.exists)
                    assert json.loads(state.read_text(encoding="utf-8-sig"))["result"] == "Found: autonomous report"
                    assert json.loads(second_state.read_text(encoding="utf-8-sig"))["result"] == "Found: second report"
                    assert answer.count("Verified") >= 1, answer
                    print("PASS generic quoted-control request", flush=True)
                if args.selected_controls:
                    trace.clear()
                    state.unlink(missing_ok=True)
                    second_state = Path(temp) / "state-1.json"
                    second_state.unlink(missing_ok=True)
                    answer = agent.run(
                        f"In window {first} look up 'autonomous report'. "
                        f"In window {second} look up 'second report'. "
                        "Check results in both windows.")
                    print("Selected-control answer:", answer[:300], flush=True)
                    wait_for(state.exists)
                    wait_for(second_state.exists)
                    assert json.loads(state.read_text(encoding="utf-8-sig"))["result"] == "Found: autonomous report"
                    assert json.loads(second_state.read_text(encoding="utf-8-sig"))["result"] == "Found: second report"
                    assert "Verified" in answer, answer
                    print("PASS local model selected controls in two windows", flush=True)
                if vision:
                    vision.close()
            print("Desktop fixture tests passed.", flush=True)
        finally:
            for handle in reversed(handles):
                with contextlib.suppress(Exception):
                    desktop.window_action(handle, "close")
            for proc in processes:
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    proc.wait(timeout=5)


if __name__ == "__main__":
    main()
