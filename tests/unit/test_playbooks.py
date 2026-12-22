"""The playbooks against a made-up Windows: each tool reads or changes a small state, so every claim can be checked."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from jarvis.agent.loop import Agent
from jarvis.agent.playbooks import find
from jarvis.agent.repair import repair, repair_kind
from jarvis.agent.stop import Stop
from jarvis.storage.store import Store
from jarvis.tools.base import Tool

MB = 1024 ** 2


class World:
    """What the fake machine is like now; the fix tools change it and the probe tools report it."""

    def __init__(self, **state):
        self.state = {"dns": "ok", "reachable": True, "link": "internet", "radio": "on", "gateway": "10.0.0.1",
                      "router_up": True, "proxy": False, "crashes": 0, "hangs": 0, "cpu": 5.0, "ram": 40.0,
                      "free_percent": 50.0, "free_gb": 200.0, "uptime_days": 2.0, "startups": 3, "temp": 0,
                      "programs": {}, "status": "visible", "no_window": False, "permission": "allow", "devices": 1,
                      "checks": [{"name": "microphone", "status": "pass"}], **state}
        self.calls: list[tuple[str, dict]] = []
        self.heals: dict[str, callable] = {}

    def _note(self, name, args):
        self.calls.append((name, args))
        if name in self.heals:
            self.heals[name](self.state, args)

    def called(self, name):
        return [args for tool, args in self.calls if tool == name]

    def tools(self):
        s = self.state

        def make(name, build, approval=False):
            def call(**args):
                self._note(name, args)
                return build(args)
            fields = {key: "string" for key in ("name", "state", "browser", "host")}
            return Tool("", call, fields | {"days": "integer", "force": "boolean"}, (), approval)

        ok = {"verified": True}
        return {
            "wifi_link": make("wifi_link", lambda a: {**ok, "link": s["link"], "say": "link"}),
            "radio": make("radio", lambda a: {**ok, "state": s["radio"], "say": "radio"}),
            "gateway_check": make("gateway_check", lambda a: {**ok, "say": "gw", "gateway": s["gateway"],
                                                                "reachable": s["router_up"]}),
            "dns_check": make("dns_check", lambda a: {**ok, "say": "dns", "dns": s["dns"],
                                                       "reachable": s["reachable"]}),
            "proxy_state": make("proxy_state", lambda a: {**ok, "say": "proxy", "proxy": s["proxy"]}),
            "app_crashes": make("app_crashes", lambda a: {**ok, "say": "crashes", "crashes": s["crashes"],
                                                           "hangs": s["hangs"]}),
            "microphone_state": make("microphone_state", lambda a: {**ok, "say": "mic state",
                                                                    "permission": s["permission"],
                                                                    "devices": s["devices"]}),
            "self_check": make("self_check", lambda a: {**ok, "say": "check", "results": s["checks"]}),
            "flush_dns": make("flush_dns", lambda a: {**ok, "say": "flushed"}),
            "renew_network_address": make("renew_network_address", lambda a: {**ok, "say": "renewed"}, True),
            "system_load": make("system_load", lambda a: {**ok, "say": "load", "cpu": s["cpu"], "ram": s["ram"],
                                                           "free_percent": s["free_percent"], "free_gb": s["free_gb"],
                                                           "uptime_days": s["uptime_days"]}),
            "top_programs": make("top_programs", lambda a: {**ok, "say": "top", "programs": s["programs"]}),
            "startup_apps": make("startup_apps", lambda a: {**ok, "say": "startup", "count": s["startups"]}),
            "temp_preview": make("temp_preview", lambda a: {**ok, "say": "temp", "bytes": s["temp"]}),
            "temp_clean": make("temp_clean", lambda a: {**ok, "say": "cleaned"}, True),
            "close_program": make("close_program", lambda a: {**ok, "say": "closed"}
                                  if not s["no_window"] or a.get("force") else {"verified": False, "say": "no window"},
                                  True),
            "application_health": make("application_health", lambda a: {**ok, "say": "health",
                                                                        "status": s["status"]}),
        }


class PlaybookTests(unittest.TestCase):
    def setUp(self):
        settle = patch("jarvis.agent.diagnosis.SETTLE_SCALE", 0)
        settle.start()
        self.addCleanup(settle.stop)
        self.approve = Mock(return_value=True)
        self.lines: list[str] = []

    def agent(self, world):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Agent(Mock(), world.tools(), Store(Path(folder.name)), Stop(), self.approve)

    def fix(self, world, kind):
        agent = self.agent(world)
        return agent, repair(agent, kind, self.lines.append)

    # ---- which kind of trouble ----------------------------------------------------------------------------------

    def test_wording_is_matched_to_the_right_playbook_and_program(self):
        for text, key, subject in (("my computer is slow", "slow_pc", ""),
                                   ("my internet is not working", "network", ""),
                                   ("steam can't connect to the internet", "network", "steam"),
                                   ("chrome is using too much memory", "app_load", "chrome"),
                                   ("word keeps crashing", "app_load", "word"), ("my disk is full", "storage", "")):
            with self.subTest(text):
                playbook, found = find(text)
                self.assertEqual((playbook.key, found), (key, subject))

    def test_older_specific_kinds_still_win_and_machine_words_are_never_a_program(self):
        self.assertEqual(repair_kind("my printer is offline"), "printer")
        self.assertEqual(repair_kind("notepad won't open"), "launch:notepad")
        self.assertEqual(repair_kind("my internet is working, but chrome isn't opening websites"), "browser:chrome")
        self.assertIsNone(find("my computer keeps crashing"))

    # ---- network ------------------------------------------------------------------------------------------------

    def test_names_failing_while_the_address_answers_is_fixed_by_clearing_the_dns_cache(self):
        world = World(dns="failing")
        world.heals["flush_dns"] = lambda s, a: s.update(dns="ok")
        _, (fixed, report) = self.fix(world, "play:network:")
        self.assertTrue(fixed, report)
        self.assertIn("DNS", report)
        self.assertEqual(world.called("renew_network_address"), [])  # the cheaper fix worked, so no more were tried

    def test_a_wifi_switch_that_is_off_is_turned_on_and_the_connection_is_measured_again(self):
        world = World(radio="off", link="disconnected", dns="offline", reachable=False, gateway="", router_up=False)
        world.heals["radio"] = lambda s, a: a.get("state") and s.update(radio="on", link="internet", dns="ok",
                                                                         reachable=True)
        _, (fixed, report) = self.fix(world, "play:network:")
        self.assertTrue(fixed, report)
        self.assertIn({"name": "wifi", "state": "on"}, world.called("radio"))

    def test_a_declined_network_change_is_never_repeated_or_replaced(self):
        world = World(dns="offline", reachable=False, router_up=False)
        self.approve.return_value = False
        agent, (fixed, report) = self.fix(world, "play:network:")
        self.assertFalse(fixed)
        self.assertIn("declined", report)
        self.assertEqual(world.called("renew_network_address"), [])

    def test_a_working_router_with_no_internet_behind_it_is_not_claimed_fixed_and_points_at_the_provider(self):
        world = World(link="local", dns="offline", reachable=False)
        _, (fixed, report) = self.fix(world, "play:network:")
        self.assertFalse(fixed)
        self.assertEqual(world.called("renew_network_address"), [{}])  # the one safe thing to try, once
        self.assertIn("provider", report)

    def test_a_healthy_connection_is_not_claimed_fixed(self):
        _, (fixed, report) = self.fix(World(), "play:network:")
        self.assertFalse(fixed)
        self.assertIn("could not reproduce", report)

    def test_a_program_that_cannot_connect_while_windows_can_gets_a_restart_that_is_not_called_a_fix(self):
        world = World()
        agent = self.agent(world)
        with patch("jarvis.agent.repair._recover_application", return_value=(True, "Verified a new process.")) as redo:
            fixed, report = repair(agent, "play:network:steam", self.lines.append)
        redo.assert_called_once()
        self.assertEqual(redo.call_args.args[1], "restart:steam")
        self.assertFalse(fixed)
        self.assertIn("cannot measure", report)

    def test_a_repaired_connection_is_followed_by_reloading_the_page_and_checking_it(self):
        world = World(dns="failing")
        world.heals["flush_dns"] = lambda s, a: s.update(dns="ok")
        with patch("jarvis.agent.repair._recover_page", return_value=(True, "The page loaded.")) as page:
            _, (fixed, report) = self.fix(world, "browser:chrome")
        page.assert_called_once()
        self.assertTrue(fixed, report)
        self.assertIn("The page loaded.", report)

    def test_a_healthy_machine_connection_hands_the_browser_to_the_page_recovery(self):
        with patch("jarvis.agent.repair._recover_page", return_value=(False, "page report")) as page:
            _, result = self.fix(World(), "browser:chrome")
        page.assert_called_once()
        self.assertEqual(result, (False, "page report"))

    # ---- a slow computer ----------------------------------------------------------------------------------------

    def test_one_program_using_the_processor_is_closed_after_approval_and_the_load_measured_again(self):
        world = World(cpu=96.0, programs={"chrome": {"bytes": 900 * MB, "cpu": 80.0},
                                          "svchost": {"bytes": MB, "cpu": 90.0}})
        world.heals["close_program"] = lambda s, a: s.update(cpu=12.0, programs={})
        _, (fixed, report) = self.fix(world, "play:slow_pc:")
        self.assertTrue(fixed, report)
        self.assertEqual(world.called("close_program"), [{"name": "chrome"}])  # never the Windows part
        self.assertIn("cannot measure how fast it feels", report)

    def test_a_program_with_no_window_to_close_is_ended_after_the_gentle_close_fails(self):
        world = World(cpu=96.0, no_window=True, status="background",
                      programs={"worker": {"bytes": 50 * MB, "cpu": 80.0}})
        world.heals["close_program"] = lambda s, a: a.get("force") and s.update(cpu=5.0, programs={})
        _, (fixed, report) = self.fix(world, "play:slow_pc:")
        self.assertTrue(fixed, report)
        self.assertEqual(world.called("close_program"), [{"name": "worker"}, {"name": "worker", "force": True}])

    def test_a_program_with_a_window_is_never_ended_by_force(self):
        world = World(cpu=96.0, no_window=True, status="visible",
                      programs={"editor": {"bytes": 50 * MB, "cpu": 80.0}})
        self.fix(world, "play:slow_pc:")
        self.assertEqual(world.called("close_program"), [{"name": "editor"}])

    def test_a_big_program_is_left_alone_while_memory_is_plentiful(self):
        world = World(cpu=10.0, ram=40.0, programs={"claude": {"bytes": 2500 * MB, "cpu": 1.0}})
        _, (fixed, report) = self.fix(world, "play:slow_pc:")
        self.assertEqual(world.called("close_program"), [])
        self.assertIn("could not reproduce", report)

    def test_a_spike_that_has_passed_by_the_time_of_the_fix_closes_nothing(self):
        world = World(cpu=96.0, programs={"chrome": {"bytes": 900 * MB, "cpu": 80.0}})
        samples = []

        def later(state, args):  # the first look finds the load; every later look finds it gone
            samples.append(1)
            if len(samples) > 1:
                state.update(programs={"chrome": {"bytes": 900 * MB, "cpu": 2.0}})
        world.heals["top_programs"] = later
        self.fix(world, "play:slow_pc:")
        self.assertGreater(len(samples), 1)
        self.assertEqual(world.called("close_program"), [])

    def test_windows_parts_are_never_chosen_to_close(self):
        world = World(cpu=96.0, programs={"svchost": {"bytes": MB, "cpu": 90.0}, "jarvis": {"bytes": MB, "cpu": 60.0}})
        self.fix(world, "play:slow_pc:")
        self.assertEqual(world.called("close_program"), [])

    def test_the_local_model_is_never_closed_to_make_the_computer_faster(self):
        world = World(cpu=96.0, programs={"llama-server": {"bytes": 4000 * MB, "cpu": 85.0}})
        self.fix(world, "play:slow_pc:")
        self.assertEqual(world.called("close_program"), [])

    def test_a_machine_that_is_not_overloaded_is_not_reported_fixed(self):
        _, (fixed, report) = self.fix(World(), "play:slow_pc:")
        self.assertFalse(fixed)
        self.assertIn("could not reproduce", report)

    def test_a_long_uptime_alone_gets_advice_and_no_change(self):
        world = World(uptime_days=40.0, ram=88.0)
        _, (fixed, report) = self.fix(world, "play:slow_pc:")
        self.assertFalse(fixed)
        self.assertEqual(world.called("close_program"), [])
        self.assertIn("not been restarted", report)  # named as a second cause beside the full memory

    def test_a_browser_error_after_a_connection_repair_is_confirmed_in_the_browser_itself(self):
        world = World(dns="failing")
        world.heals["flush_dns"] = lambda s, a: s.update(dns="ok")
        with patch("jarvis.agent.repair._recover_page", return_value=(False, "page still blank")):
            _, (fixed, report) = self.fix(world, "browser:chrome")
        self.assertFalse(fixed)
        self.assertIn("could not confirm the page in Chrome", report)

    # ---- one program --------------------------------------------------------------------------------------------

    def test_a_program_grown_huge_is_restarted_and_its_memory_measured_again(self):
        world = World(programs={"winword": {"bytes": 3000 * MB, "cpu": 2.0}}, status="visible")
        agent = self.agent(world)

        def restart(*args):
            world.state["programs"] = {"winword": {"bytes": 200 * MB, "cpu": 1.0}}
            return True, "Verified a new responsive word process."

        with patch("jarvis.agent.repair._recover_application", side_effect=restart):
            fixed, report = repair(agent, "play:app_load:word", self.lines.append)
        self.assertTrue(fixed, report)
        self.assertIn("200 MB", report)

    def test_crashes_in_the_log_cannot_be_measured_away_so_a_restart_is_not_called_a_fix(self):
        world = World(programs={"excel": {"bytes": 100 * MB, "cpu": 1.0}}, crashes=3)
        agent = self.agent(world)
        with patch("jarvis.agent.repair._recover_application", return_value=(True, "Verified a new process.")):
            fixed, report = repair(agent, "play:app_load:excel", self.lines.append)
        self.assertFalse(fixed)
        self.assertIn("cannot measure", report)

    def test_missing_post_restart_measurement_does_not_train_the_repair_history(self):
        world = World(programs={"excel": {"bytes": 2000 * MB, "cpu": 1}})
        agent = self.agent(world)

        def restart(*args):
            world.state["programs"] = {}
            return True, "New process."

        with patch("jarvis.agent.repair._recover_application", side_effect=restart), \
                patch.object(agent.store, "record_repair") as learn:
            fixed, report = repair(agent, "play:app_load:excel", self.lines.append)
            learn.assert_not_called()
        self.assertFalse(fixed)
        self.assertIn("could not measure CPU", report)

    def test_declining_restart_ends_the_case_even_with_multiple_causes(self):
        world = World(programs={"excel": {"bytes": 2000 * MB, "cpu": 72}}, crashes=3)
        with patch("jarvis.agent.repair._recover_application", return_value=(False, "Restart declined.")) as recover:
            _, (fixed, report) = self.fix(world, "play:app_load:excel")
            recover.assert_called_once()
        self.assertFalse(fixed)
        self.assertIn("declined", report)

    def test_inconclusive_app_checks_never_authorize_a_restart(self):
        for status, sample in (("ambiguous", {"bytes": 3000 * MB, "cpu": 90}), ("visible", {}),
                               ("visible", {"bytes": None, "cpu": 2}), ("background", {})):
            agent = self.agent(World(status=status, programs={"excel": sample}, crashes=3))
            with patch("jarvis.agent.repair._recover_application") as recover:
                fixed, report = repair(agent, "play:app_load:excel", self.lines.append)
                recover.assert_not_called()
            self.assertFalse(fixed)
            self.assertIn("changed nothing", report)

    def test_a_program_that_is_not_running_is_said_to_be_not_running(self):
        world = World(status="absent")
        _, (fixed, report) = self.fix(world, "play:app_load:nonesuch")
        self.assertFalse(fixed)
        self.assertIn("not running", report)

    # ---- a microphone -------------------------------------------------------------------------------------------

    def test_a_microphone_blocked_by_windows_privacy_is_named_and_no_setting_is_changed(self):
        world = World(permission="deny")
        _, (fixed, report) = self.fix(world, "play:microphone:zoom")
        self.assertFalse(fixed)
        self.assertIn("blocking microphone access", report)
        self.assertIn("I will not change a privacy setting myself", report)
        self.assertEqual([name for name, _ in world.calls if name not in {"microphone_state", "self_check"}], [])

    def test_a_working_microphone_in_windows_points_at_the_programs_own_setting(self):
        world = World(checks=[{"name": "microphone", "status": "pass"}])
        _, (fixed, report) = self.fix(world, "play:microphone:zoom")
        self.assertFalse(fixed)
        self.assertIn("could not reproduce", report)

    def test_no_device_beats_no_signal(self):
        world = World(devices=0, checks=[{"name": "microphone", "status": "fail"}])
        _, (_, report) = self.fix(world, "play:microphone:")
        self.assertIn("no microphone is connected", report)

    # ---- a full drive -------------------------------------------------------------------------------------------

    def test_temporary_files_are_cleared_and_the_free_space_measured_again(self):
        world = World(free_percent=4.0, free_gb=9.0, temp=2000 * MB)
        world.heals["temp_clean"] = lambda s, a: s.update(free_percent=12.0, free_gb=30.0)
        _, (fixed, report) = self.fix(world, "play:storage:")
        self.assertTrue(fixed, report)
        self.assertIn("30.0 GB", report)

    def test_a_full_drive_with_nothing_safe_to_delete_says_so(self):
        _, (fixed, report) = self.fix(World(free_percent=3.0, free_gb=5.0), "play:storage:")
        self.assertFalse(fixed)
        self.assertEqual(report.count("Tried"), 0)
        self.assertIn("large files", report)

    # ---- end to end and memory ----------------------------------------------------------------------------------

    def test_a_spoken_request_runs_the_repair_and_a_result_is_remembered(self):
        world = World(dns="failing")
        world.heals["flush_dns"] = lambda s, a: s.update(dns="ok")
        agent = self.agent(world)
        said = agent.run("fix my internet is not working")
        self.assertIn("Fixed", said)
        self.assertTrue(agent.store.problem()["solved"])
        history = agent.store.repair_history("network")
        self.assertEqual([(row[3], row[4], row[5]) for row in history], [("dns", "flush_dns", 1)])

    def test_the_history_and_the_same_problem_again_come_from_what_was_recorded(self):
        world = World(dns="failing")
        world.heals["flush_dns"] = lambda s, a: s.update(dns="ok")
        agent = self.agent(world)
        self.assertIn("no repairs on record", agent.run("show repair history"))
        self.assertIn("no earlier repair", agent.run("fix the same problem as last week"))
        agent.run("fix my internet is not working")
        history = agent.run("show repair history")
        self.assertIn("network", history)
        self.assertIn("flush dns and it worked", history)
        world.state["dns"] = "failing"
        again = agent.run("fix the same problem as last week")
        self.assertIn("Same problem as last time: network", again)
        self.assertIn("Fixed", again)


if __name__ == "__main__":
    unittest.main()
