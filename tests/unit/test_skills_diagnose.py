"""The diagnosis probes, against made-up network and event-log answers: they read, and say what they saw."""
import subprocess
import unittest

from jarvis.tools.skills_diagnose import DiagnoseSkills


def make(**parts):
    return DiagnoseSkills(**parts)


class DnsTests(unittest.TestCase):
    def test_every_name_resolving_is_ok(self):
        found = make(resolve=lambda host: True, reach=lambda: True).dns_check()
        self.assertEqual((found["dns"], found["failed"]), ("ok", []))

    def test_names_failing_while_the_address_answers_points_at_dns(self):
        found = make(resolve=lambda host: False, reach=lambda: True).dns_check()
        self.assertEqual(found["dns"], "failing")
        self.assertIn("DNS", found["say"])

    def test_nothing_answering_at_all_is_a_missing_connection_not_dns(self):
        found = make(resolve=lambda host: False, reach=lambda: False).dns_check()
        self.assertEqual(found["dns"], "offline")

    def test_one_dead_name_is_only_partial(self):
        found = make(resolve=lambda host: "microsoft.com" in host, reach=lambda: True).dns_check()
        self.assertEqual(found["dns"], "partial")

    def test_a_named_host_is_checked_and_nonsense_is_refused(self):
        self.assertEqual(make(resolve=lambda host: True, reach=lambda: True).dns_check("example.com")["resolved"],
                         ["example.com"])
        self.assertFalse(make().dns_check("not a host; rm -rf")["verified"])


class GatewayTests(unittest.TestCase):
    def test_a_router_that_answers(self):
        found = make(shell=lambda script: "192.168.1.1\n", ping=lambda address: True).gateway_check()
        self.assertEqual((found["gateway"], found["reachable"]), ("192.168.1.1", True))

    def test_a_router_that_does_not_answer(self):
        found = make(shell=lambda script: "192.168.1.1", ping=lambda address: False).gateway_check()
        self.assertFalse(found["reachable"])
        self.assertIn("does not answer", found["say"])

    def test_no_route_means_no_connection(self):
        found = make(shell=lambda script: "").gateway_check()
        self.assertEqual((found["gateway"], found["reachable"]), ("", False))


class ProxyAndCrashTests(unittest.TestCase):
    def test_proxy_flag_is_reported_and_unreadable_is_not_a_guess(self):
        self.assertTrue(make(proxy=lambda browser: True).proxy_state("chrome")["proxy"])
        self.assertFalse(make(proxy=lambda browser: None).proxy_state()["verified"])

    def test_the_browser_name_reaches_the_policy_check_only_when_it_is_a_browser(self):
        seen = []
        make(proxy=lambda browser: seen.append(browser) or False).proxy_state("notepad")
        make(proxy=lambda browser: seen.append(browser) or False).proxy_state("Edge")
        self.assertEqual(seen, ["", "edge"])

    def test_crashes_and_freezes_are_counted_with_the_faulting_module(self):
        rows = "2026-12-20T09:00:00|1000|ntdll.dll\n2026-12-19T09:00:00|1000|ntdll.dll\n2026-12-18T09:00:00|1002|\n"
        found = make(shell=lambda script: rows).app_crashes("Chrome.exe", 7)
        self.assertEqual((found["crashes"], found["hangs"], found["modules"]), (2, 1, ["ntdll.dll"]))
        self.assertIn("ntdll.dll", found["say"])

    def test_no_events_means_none_and_a_script_cannot_be_injected_through_the_name(self):
        found = make(shell=lambda script: "").app_crashes("word")
        self.assertEqual((found["crashes"], found["hangs"]), (0, 0))
        self.assertFalse(make(shell=lambda script: "boom").app_crashes("x' ; calc")["verified"])


class LoadTests(unittest.TestCase):
    def test_the_numbers_come_back_beside_the_sentence(self):
        now = {"cpu": 12.0, "ram": 71.0, "free_gb": 40.2, "free_percent": 18.0, "uptime_days": 3.5}
        found = make(load=lambda: now).system_load()
        self.assertEqual((found["cpu"], found["ram"], found["free_percent"]), (12.0, 71.0, 18.0))
        self.assertIn("3.5 days", found["say"])

    def test_an_unreadable_machine_is_not_a_guess(self):
        def broken():
            raise OSError("no")
        self.assertFalse(make(load=broken).system_load()["verified"])


class HardwareTests(unittest.TestCase):
    def test_a_drive_windows_calls_unhealthy_is_named(self):
        shell = lambda script: "Disk A|Healthy|OK\nDisk B|Warning|OK"  # noqa: E731
        found = make(shell=shell, power=lambda: (80, True)).hardware_health()
        self.assertEqual((found["drives"], found["unhealthy"], found["battery"]), (2, ["Disk B"], 80))
        self.assertIn("not healthy: Disk B", found["say"])

    def test_no_drive_report_and_no_battery_are_said_not_guessed(self):
        found = make(shell=lambda script: "", power=lambda: None).hardware_health()
        self.assertEqual((found["drives"], found["battery"]), (0, -1))
        self.assertIn("did not report drive health", found["say"])


class MicrophoneTests(unittest.TestCase):
    def test_the_privacy_switch_and_the_device_count_are_both_reported(self):
        found = make(permission=lambda: "deny", shell=lambda script: "0").microphone_state()
        self.assertEqual((found["permission"], found["devices"]), ("deny", 0))
        self.assertIn("no microphone is connected", found["say"])

    def test_an_unreadable_setting_is_unknown_rather_than_allowed(self):
        found = make(permission=lambda: "unknown", shell=lambda script: "garbled").microphone_state()
        self.assertEqual(found["permission"], "unknown")
        self.assertIn("could not read", found["say"])


class RenewTests(unittest.TestCase):
    def test_renew_reports_what_windows_said(self):
        done = subprocess.CompletedProcess([], 0, "", "")
        self.assertTrue(make(renew=lambda: done).renew_network_address()["verified"])
        failed = subprocess.CompletedProcess([], 1, "", "")
        self.assertFalse(make(renew=lambda: failed).renew_network_address()["verified"])

    def test_renewing_asks_first(self):
        self.assertIs(make().tools()["renew_network_address"].approval, True)


if __name__ == "__main__":
    unittest.main()
