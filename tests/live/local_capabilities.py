"""Run local agent requests against Windows and disposable files with all approvals denied."""
import tempfile
import time
from pathlib import Path

from jarvis.agent.commands import match_command
from jarvis.agent.planner import parse_plan, request_plan
from jarvis.agent.proactive import battery
from jarvis.agent.watch_commands import match_watch
from jarvis.app.factory import create_agent
from jarvis.config import Settings
from jarvis.models.types import Call
from jarvis.storage.store import Store
from jarvis.tools.watchers import WatchBoard
from jarvis.util.waiting import wait_until


def main():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        work = root / "documents"
        work.mkdir()
        settings = Settings(provider="qwen", model="qwen3-vl-2b", base_url="", workspace=work,
                            data_dir=root, planning=True)
        agent = create_agent(settings, lambda *_: False)
        try:
            run = agent.run
            apps = agent.execute(Call("live", "list_apps", {}))
            assert "notepad" in str(apps).casefold()
            assert agent.extras.log.activity_summary(match="list_apps")["total"]
            print("PASS installed application discovery and audit summary")
            reading = battery()
            if reading is None:
                print("SKIP battery unavailable")
            else:
                assert 0 <= reading[0] <= 100
                condition = "above 0" if reading[0] > 0 else "below 100"
                order = match_watch(f"tell me when the battery is {condition} percent")
                notifications = []
                board = WatchBoard(notify=lambda message, title: notifications.append(message))
                try:
                    board.watch_condition(**order.arguments)
                    wait_until(lambda: notifications, timeout=5)
                    assert condition in notifications[0]
                finally:
                    board.stop_watching()
                print("PASS Windows battery reading and conditional reminder")
            report = agent.execute(Call("live", "temp_preview", {}))
            assert report.get("verified"), report.get("error")
            print("PASS temporary storage preview")
            outside = root / "outside.txt"
            outside.write_text("scope check", encoding="utf-8")
            blocked = agent.execute(Call("live", "read_file", {"path": str(outside)}))
            assert blocked.get("error") and "text" not in blocked
            refused = agent.execute(Call("live", "write_file", {"path": "declined.txt", "text": "approval check"}))
            assert "declined" in refused["error"].lower() and not (work / "declined.txt").exists()
            print("PASS workspace boundary and refusal of an actual file write")
            (work / "study.txt").write_text("The lighthouse project uses amber glass.", encoding="utf-8")
            docs = agent.extras.docs
            docs.build([work])
            assert "study.txt" in str(docs.search_documents("lighthouse"))
            print("PASS document indexing and retrieval")
            plan = parse_plan('[{"goal":"read study.txt","after":[2]},'
                              '{"goal":"locate","steps":["list files"]}]')
            assert plan[0].groups == ("locate",)
            files, text = (agent.execute(match_command(step.goal)) for step in plan)
            assert "study.txt" in str(files), files
            assert "amber glass" in str(text), text
            print("PASS ordered nested plan and workspace file checks")
            archive = work / "archive"
            archive.mkdir()
            (work / "study.txt").rename(archive / "study.txt")
            assert "amber glass" in run("read study.txt")
            other = work / "other"
            other.mkdir()
            (other / "study.txt").write_text("private alternate", encoding="utf-8")
            ambiguous = run("read study.txt")
            assert "Several files" in ambiguous, ambiguous
            assert "amber glass" not in ambiguous and "private alternate" not in ambiguous
            (archive / "study.txt").rename(work / "study.txt")
            print("PASS moved document recovery and duplicate-name refusal")
            assert "expires" in run("remember for 2 seconds that saffron lantern")
            assert "saffron lantern" in run("list memories")
            time.sleep(2.1)
            assert "saffron lantern" not in run("list memories")
            assert not agent.store.related("saffron lantern")
            print("PASS timed fact expired without semantic recall")
            run("remember that Lighthouse uses blue glass")
            assert "updated" in run("correct memory Lighthouse uses blue glass to Lighthouse uses amber glass")
            run("link Lighthouse to Beacon")
            run("link Beacon to Harbour")
            assert "Harbour" in run("what is connected to Lighthouse")
            run("add Lighthouse to my voice vocabulary")
            reopened = Store(root)
            assert "Lighthouse" in reopened.preference("voice_vocabulary")
            assert "Lighthouse uses amber glass" in reopened.recall("Lighthouse")
            assert reopened.related("Harbour")
            print("PASS corrections, vocabulary, graph, episodic and persistent retrieval")
            planner = agent.extras.planner
            planner.add_task("Inspect lens", priority="high")
            planner.add_event("Lighthouse", "tomorrow at 10 am", place="Studio")
            meeting = run("prepare for my next meeting")
            assert all(term in meeting for term in ("Studio", "amber glass", "Inspect lens")), meeting
            assert "Inspect lens" in run("morning briefing")
            print("PASS meeting preparation and daily briefing")
            missing = agent.execute(Call("live", "read_file", {"path": "missing.txt"}))
            assert missing.get("error")
            goal = "Read the Lighthouse notes in study.txt"
            why = agent.solver.diagnose(goal, missing["error"], "")
            assert "missing" in why.lower(), why
            revised = request_plan(agent, goal, failure=why, observation=str(files))
            assert len(revised) == 1
            call = match_command(revised[0].goal)
            assert call.name == "read_text" and call.arguments == {"path": "study.txt"}
            assert "amber glass" in agent.execute(call)["text"]
            print("PASS recovery after a failed file read without opening or closing an editor")
        finally:
            agent.extras.shutdown()
            if agent.model._qwen:
                agent.model._qwen.close()


if __name__ == "__main__":
    main()
