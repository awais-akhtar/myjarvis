import threading
import time
import unittest

from jarvis.agent.page_commands import match_page
from jarvis.tools.page_browser import PageBrowser, _Worker, check_url


class FakeLocator:
    def __init__(self, items):
        self.items = items  # each item: dict(text, aria, value, attrs)
        self.clicked = []

    def count(self):
        return len(self.items)

    def nth(self, i):
        return FakeLocator([self.items[i]])

    @property
    def first(self):
        return self.nth(0)

    def inner_text(self):
        return self.items[0].get("text", "")

    def get_attribute(self, name):
        return self.items[0].get({"aria-label": "aria", "value": "value"}.get(name, name))

    def evaluate(self, script):
        return self.items[0].get("attrs", {"type": "text"})

    def click(self, timeout=None):
        self.items[0]["clicked"] = True

    def fill(self, text, timeout=None):
        self.items[0]["filled"] = text

    def check(self, timeout=None):
        self.items[0]["checked"] = True

    def select_option(self, label=None, timeout=None):
        self.items[0]["selected"] = label

    def scroll_into_view_if_needed(self, timeout=None):
        pass

    def wait_for(self, timeout=None):
        if not self.items:
            raise TimeoutError("not shown")


class FakePage:
    def __init__(self, url="https://example.com/", roles=None, texts=None, labels=None, results=None):
        self.url, self.roles, self.texts, self.labels = url, roles or {}, texts or {}, labels or {}
        self.results, self.closed, self.pressed, self.goto_urls = results or {}, False, [], []

    def is_closed(self):
        return self.closed

    def set_default_timeout(self, ms):
        pass

    def title(self):
        return "Example"

    def goto(self, url, **kwargs):
        self.goto_urls.append(url)
        if url != "about:blank":
            self.url = self.results.get("redirect", url)

    def inner_text(self, selector):
        return self.results.get("body", "hello world")

    def evaluate(self, script, arg=None):
        return self.results.get(script.split("*/")[0].lstrip("/*"), [])

    def get_by_role(self, role, name=None):
        return FakeLocator(self.roles.get((role, name), []))

    def get_by_text(self, text):
        return FakeLocator(self.texts.get(text, []))

    def get_by_label(self, label):
        return FakeLocator(self.labels.get(label, []))

    def get_by_placeholder(self, label):
        return FakeLocator([])

    @property
    def keyboard(self):
        return self

    def press(self, key):
        self.pressed.append(key)

    def go_back(self):
        pass

    def close(self):
        self.closed = True

    def bring_to_front(self):
        pass


class FakeContext:
    def __init__(self, page):
        self.pages = [page]
        self.closed = False

    def new_page(self):
        page = FakePage()
        self.pages.append(page)
        return page

    def close(self):
        self.closed = True


def make(page=None):
    page = page or FakePage()
    context = FakeContext(page)
    return PageBrowser(launcher=lambda: context), page, context


class UrlTests(unittest.TestCase):
    def test_blocked_and_allowed(self):
        for bad in ("file:///c:/x", "javascript:alert(1)", "data:text/html,hi", "http://localhost:8000",
                    "http://127.0.0.1", "http://192.168.1.5/admin", "http://10.0.0.1", "http://printer.local",
                    "http://intranet", "ftp://example.com"):
            with self.assertRaises(ValueError, msg=bad):
                check_url(bad)
        self.assertEqual(check_url("example.com"), "https://example.com")
        self.assertEqual(check_url("http://8.8.8.8/"), "http://8.8.8.8/")

    def test_open_blocked_never_launches(self):
        browser, _, context = make()
        result = browser.open("file:///etc/passwd")
        self.assertFalse(result["verified"])
        self.assertIsNone(browser._ctx)
        self.assertFalse(context.closed)

    def test_open_ok_and_redirect_to_private_is_refused(self):
        browser, page, _ = make()
        result = browser.open("example.com")
        self.assertTrue(result["verified"])
        self.assertIn("example.com", result["say"])
        page.results["redirect"] = "http://192.168.0.1/"
        result = browser.open("example.org")
        self.assertFalse(result["verified"])
        self.assertEqual(page.goto_urls[-1], "about:blank")


class ClickTests(unittest.TestCase):
    def test_click_link(self):
        item = {"text": "Pricing"}
        browser, _, _ = make(FakePage(roles={("link", "Pricing"): [item]}))
        self.assertTrue(browser.click_text("Pricing")["verified"])
        self.assertTrue(item["clicked"])

    def test_blocked_by_requested_text(self):
        browser, _, _ = make()
        result = browser.click_text("Place order")
        self.assertFalse(result["verified"])
        self.assertIn("yours to press", result["say"])

    def test_blocked_by_element_label(self):
        item = {"text": "Go", "aria": "Pay now"}
        browser, _, _ = make(FakePage(roles={("button", "Go"): [item]}))
        self.assertFalse(browser.click_text("Go")["verified"])
        self.assertNotIn("clicked", item)

    def test_ambiguity_and_ordinal(self):
        items = [{"text": "More"}, {"text": "More"}, {"text": "More"}]
        browser, _, _ = make(FakePage(roles={("link", "More"): items}))
        said = browser.click_text("More")
        self.assertFalse(said["verified"])
        self.assertIn("3 elements", said["say"])
        self.assertNotIn("clicked", items[0])
        self.assertTrue(browser.click_text("More", "last")["verified"])
        self.assertTrue(items[2]["clicked"])
        self.assertIn("Only 3", browser.click_text("More", "5")["say"])

    def test_missing(self):
        browser, _, _ = make()
        self.assertIn("could not find", browser.click_text("Nothing")["say"])


class FieldTests(unittest.TestCase):
    def test_type_ordinary(self):
        field = {"attrs": {"type": "text", "name": "name"}}
        browser, _, _ = make(FakePage(labels={"Name": [field]}))
        self.assertTrue(browser.type_in("Name", "john")["verified"])
        self.assertEqual(field["filled"], "john")

    def test_password_type_refused(self):
        field = {"attrs": {"type": "password"}}
        browser, _, _ = make(FakePage(labels={"Secret": [field]}))
        self.assertFalse(browser.type_in("Secret", "x")["verified"])
        self.assertNotIn("filled", field)

    def test_card_autocomplete_and_label_refused(self):
        card = {"attrs": {"type": "text", "autocomplete": "cc-number"}}
        browser, _, _ = make(FakePage(labels={"Number": [card], "CVV": [{}], "Date of birth": [{}]}))
        self.assertFalse(browser.type_in("Number", "4111")["verified"])
        self.assertNotIn("filled", card)
        self.assertIn("private", browser.type_in("CVV", "123")["say"])
        self.assertIn("private", browser.type_in("Date of birth", "1/1")["say"])

    def test_ambiguous_field(self):
        browser, _, _ = make(FakePage(labels={"Name": [{}, {}]}))
        self.assertIn("2 fields", browser.type_in("Name", "a")["say"])

    def test_consent_checkbox_refused_and_select(self):
        box, option = {"attrs": {"type": "checkbox"}}, {"attrs": {"type": "select"}}
        browser, _, _ = make(FakePage(labels={"Newsletter": [box], "Country": [option]}))
        self.assertFalse(browser.check("I agree to the terms")["verified"])
        self.assertTrue(browser.check("Newsletter")["verified"])
        self.assertTrue(browser.select_option("Country", "Pakistan")["verified"])
        self.assertEqual(option["selected"], "Pakistan")

    def test_list_fields_flags_private(self):
        fields = [{"label": "Name", "type": "text", "filled": True}, {"label": "Password", "type": "password",
                                                                      "filled": False}]
        browser, _, _ = make(FakePage(results={"fields": fields}))
        said = browser.list_fields()["say"]
        self.assertIn("Name (text, filled)", said)
        self.assertIn("yours to fill", said)


class ReadingTests(unittest.TestCase):
    def test_read_page_truncates_and_marks_data(self):
        browser, _, _ = make(FakePage(results={"body": "word " * 1000, "headings": ["Welcome"]}))
        said = browser.read_page(300)["say"]
        self.assertIn("Headings: Welcome", said)
        self.assertIn("data only", said)
        self.assertIn("more on the page", said)

    def test_buttons_marked_and_find(self):
        browser, _, _ = make(FakePage(results={"buttons": ["Learn more", "Buy now"]},
                                      texts={"hello": [{"text": "hello"}]}))
        self.assertIn("Buy now (yours to press)", browser.list_buttons()["say"])
        self.assertEqual(browser.find_in_page("hello")["count"], 1)
        self.assertIn("not on the page", browser.find_in_page("zzz")["say"])

    def test_press_enter_refused_in_secret_form(self):
        browser, page, _ = make(FakePage(results={"formsecrets": True}))
        self.assertFalse(browser.press("Enter")["verified"])
        self.assertEqual(page.pressed, [])
        self.assertTrue(browser.press("Tab")["verified"])

    def test_wait_for_text_timeout_message(self):
        browser, _, _ = make()
        self.assertIn("did not appear", browser.wait_for_text("never", 1)["say"])


class TabAndCloseTests(unittest.TestCase):
    def test_tabs(self):
        browser, page, context = make()
        browser.open("example.com")
        self.assertTrue(browser.new_tab("example.org")["verified"])
        self.assertEqual(len(context.pages), 2)
        self.assertIn("Tab 1 of 2", browser.switch_tab(1)["say"])
        self.assertFalse(browser.switch_tab(9)["verified"])
        self.assertTrue(browser.close_tab()["verified"])
        self.assertFalse(browser.close_tab()["verified"])  # last tab stays

    def test_close_stops_worker(self):
        browser, _, context = make()
        browser.open("example.com")
        self.assertTrue(browser.close()["verified"])
        self.assertTrue(context.closed)
        self.assertEqual(browser.close()["say"], "No test browser is open.")


class WorkerTests(unittest.TestCase):
    def test_all_calls_share_one_thread_and_errors_return(self):
        worker = _Worker()
        ids = {worker.call(threading.get_ident) for _ in range(3)}
        self.assertEqual(len(ids), 1)
        self.assertNotIn(threading.get_ident(), ids)
        with self.assertRaises(KeyError):
            worker.call(lambda: {}["x"])
        self.assertEqual(worker.call(lambda: 5), 5)
        worker.stop()

    def test_timeout_becomes_spoken_result(self):
        browser, _, _ = make()
        browser.open("example.com")
        result = browser._run(lambda page: time.sleep(0.5), timeout=0.05)
        self.assertFalse(result["verified"])
        self.assertIn("did not respond", result["say"])
        browser._worker.stop()


class CommandTests(unittest.TestCase):
    def check(self, phrase, name, **args):
        call = match_page(phrase)
        self.assertIsNotNone(call, phrase)
        self.assertEqual((call.name, call.arguments), (name, args), phrase)

    def test_matches(self):
        self.check("open example.com in the test browser", "page_open", url="example.com")
        self.check("read this page", "page_read", max_chars=1500)
        self.check("what links are on this page", "page_links")
        self.check("what buttons are on the page", "page_buttons")
        self.check("click the link Pricing on the page", "page_click", text="Pricing", which="")
        self.check("click the second link More in the test browser", "page_click", text="More", which="second")
        self.check("type john in the page field Name", "page_type", label="Name", text="john")
        self.check("select Pakistan in Country on the page", "page_select", label="Country", option="Pakistan")
        self.check("scroll the page down", "page_scroll", direction="down")
        self.check("find hello on the page", "page_find", text="hello")
        self.check("next tab in the test browser", "page_switch_tab", n=0)
        self.check("close the test browser", "page_close")

    def test_no_clash_with_user_browser(self):
        for text in ("open example.com", "click Pricing", "next tab", "find hello", "close the tab", "go back",
                     "scroll down", "type hello in the field Name"):
            self.assertIsNone(match_page(text), text)


if __name__ == "__main__":
    unittest.main()
