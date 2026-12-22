"""Single source of truth for tool schemas, execution and approval policy."""
from functools import partial

from ..agent.macros import MacroBoard
from . import (
    desktop,
    explorer,
    filing,
    layouts,
    lookup,
    machine,
    mouse,
    office,
    office_edit,
    pointing,
    popups,
    reading,
    research,
    screens,
    system,
    window_voice,
)
from .actions import HostActions, routine_query
from .base import Tool
from .control_session import ControlSession
from .documents import Documents
from .focus_mode import FocusMode
from .forms import DetailsBook, DownloadSorter, FormFiller
from .reading_files import FileReader
from .screen import ScreenSession
from .timers import TimerBoard
from .undo import UndoLog
from .watchers import WatchBoard

STRING, INTEGER, BOOLEAN = "string", "integer", "boolean"


def build(workspace, data_dir=None, stop=None, controls=None, local_vision=False, locate=None, describe=None):
    from .pdf import edit

    files = system.Workspace(workspace)
    timers, watches, undo_log = TimerBoard(), WatchBoard(), UndoLog()
    macros, reader = MacroBoard(data_dir or workspace), FileReader(files)
    saved_layouts, focus = layouts.Layouts(data_dir or workspace), FocusMode(timers)

    def moving(_args):  # moving around needs no click once the user has allowed routine controls
        return not controls.routine_enabled
    controls = controls or ControlSession()
    screen = ScreenSession(controls)
    documents = Documents(files, controls)
    host = HostActions(workspace, data_dir, stop)
    details, sorter = DetailsBook(data_dir or workspace), DownloadSorter()
    filler = FormFiller(controls, details)
    s, i, b = STRING, INTEGER, BOOLEAN
    tools = {
        "list_windows": Tool("List visible desktop windows.", desktop.list_windows, {}),
        "active_window": Tool("Inspect the foreground window and its handle.", desktop.active_window, {}),
        "target_window": Tool("Inspect the frontmost window that does not belong to Jarvis.",
                              desktop.target_window, {}),
        "list_apps": Tool("List installed Windows application names.",
                          lambda: list(desktop.list_apps()), {}),
        "open_app": Tool(
            "Open an app by Start menu name, or notepad, calculator, explorer or vscode.",
            desktop.open_app, {"app": s}, ("app",), True),
        "window_state": Tool(
            "Minimize, maximize, restore, close, focus or snap a window by name; empty name is the one in front.",
            window_voice.window_state, {"action": s, "name": s}, ("action",),
            lambda args: args["action"] == "close"),
        "window_action": Tool(
            "Focus, minimize, maximize, restore, repaint or close a window by handle.", desktop.window_action,
            {"handle": i, "action": s}, ("handle", "action"),
            lambda args: not (controls.routine_enabled and args.get("action") == "focus")),
        "inspect_window": Tool(
            "Observe a window and obtain control references. Optional query filters control names; "
            "optional within limits the view to the named dialog or panel.",
            controls.inspect, {"handle": i, "query": s, "within": s}, ("handle",)),
        "verify_window_text": Tool(
            "Verify text in a visible result label, excluding editable fields.",
            controls.verify_text, {"handle": i, "text": s}, ("handle", "text")),
        "control_action": Tool(
            "Act on a uniquely named control in a window. Supply handle, name and action: focus, "
            "invoke, select, toggle, expand, collapse, or set_text. Supply text for set_text. "
            "When several controls share a name, supply within, the name of the dialog or panel "
            "that contains the one you want.",
            controls.act_named, {"handle": i, "name": s, "action": s, "text": s, "within": s},
            ("handle", "name", "action"), controls.requires_named_approval),
        "input_action": Tool(
            "Type, scroll or draw a shape (line, square, rectangle, triangle, cross; put the name in text) in the "
            "active window. For clicking use screen_click or control_action.",
            host.input_text, {"handle": i, "action": s, "x": i, "y": i, "text": s, "amount": i},
            ("handle", "action"), True),
        "mouse": Tool(
            "Control the mouse by screen position. action: position, move, click, double, right, middle or drag. "
            "target: pixels like 500,300, a place (center, top left, bottom right...), a step like 'left 200', or "
            "empty for the current position. For drag, to is where it ends.",
            mouse.mouse, {"action": s, "target": s, "to": s}, ("action",),
            lambda args: args.get("action") != "position"),
        "app_shortcut": Tool("Use a foreground app shortcut. Choose from " + ", ".join(desktop.APP_SHORTCUTS),
                             desktop.app_shortcut, {"command": s}, ("command",), True),
        "press_key": Tool(
            "Send a supported key or shortcut to an active window. Supported shortcuts include "
            "ctrl+a, ctrl+c, ctrl+v, ctrl+s, ctrl+z and ctrl+f.",
            host.press_key, {"handle": i, "key": s}, ("handle", "key"), True),
        "open_url": Tool("Open an http or https address in the user's own browser.", desktop.open_url,
                         {"url": s}, ("url",), True),
        "open_settings": Tool("Open a supported Windows Settings page.", desktop.open_settings,
                              {"page": s}, ("page",), True),
        "screenshot": Tool(
            "Capture the screen for visual inspection. Returns snapshot ID, image size and active window.",
            screen.capture, {}, approval=not local_vision),
        "save_document": Tool(
            "Save the document open in a window to a new file inside the workspace, using the application's "
            "own Save As dialog. Supply the window handle and a workspace-relative path with the extension.",
            documents.save_as, {"handle": i, "path": s}, ("handle", "path"), True),
        "screen_click": Tool(
            "Click a visible pixel in the active window using the latest screenshot ID. "
            "Supply the visible control label.",
            screen.click, {"snapshot": s, "x": i, "y": i, "label": s},
            ("snapshot", "x", "y", "label"), screen.requires_approval),
        "list_files": Tool("List files within the configured workspace.", files.list_files, {"path": s}),
        "find_files": Tool("Find workspace files by name, or with content true by the text they contain.",
                           files.find_files, {"query": s, "content": "boolean"}, ("query",)),
        "file_info": Tool("Size, line count, word count and last change of a workspace file.", files.file_info,
                          {"path": s}, ("path",)),
        "read_file": Tool("Read a UTF-8 file within the workspace.", files.read_file,
                          {"path": s}, ("path",)),
        "write_file": Tool("Write or overwrite a UTF-8 workspace file.", files.write_file,
                           {"path": s, "text": s}, ("path", "text"), True),
        "file_task": Tool(
            "Manage a workspace item without overwriting. action is folder, create (target is the text), "
            "append (target is a line), copy or move (target is the destination), or open in its default app.",
            files.file_task, {"action": s, "path": s, "target": s}, ("action", "path"), True),
        "office_pdf": Tool("Export the active Word, Excel or PowerPoint file as a new workspace PDF.",
                           partial(office_edit.export_pdf, files), {"app": s, "path": s}, ("app", "path"), True),
        "edit_pdf": Tool("Create a new workspace PDF. Merge with other, extract, remove, stamp text or rotate "
                         "pages clockwise. Page numbers start at 1.", partial(edit, files),
                         {"source": s, "path": s, "action": s, "first": i, "last": i, "other": s, "text": s},
                         ("source", "path", "action"), True),
        "make_pdf": Tool(
            "Create a new .pdf in the workspace from exactly one of text, source (a .txt or .md file) or url.",
            host.make_pdf, {"path": s, "text": s, "source": s, "url": s}, ("path",), True),
        "system_info": Tool("Read battery, disk, ip, name, apps, uptime or wifi for this computer.",
                            system.system_info, {"topic": s}, ("topic",)),
        "system_report": Tool("A short health report: battery, memory, CPU, disk space, uptime and connection.",
                              system.system_report, {}),
        "save_screenshot": Tool("Save a screenshot of the screen into the workspace.", files.save_screenshot, {},
                                approval=True),
        "clipboard": Tool("Read, set (with text) or clear the clipboard text.", system.clipboard,
                          {"action": s, "text": s}, ("action",), lambda args: args.get("action") != "read"),
        "brightness": Tool("Set the built-in display brightness: action up, down or set (with level 0-100).",
                           system.brightness, {"action": s, "level": i}, ("action",), True),
        "open_folder": Tool("Open Downloads, Documents, Desktop, Pictures, Music or Videos in File Explorer.",
                            system.open_folder, {"name": s}, ("name",), moving),
        "lock_screen": Tool("Lock the Windows session.", system.lock_screen, {}, approval=True),
        "volume": Tool("Set Windows output or one active app volume from 0 to 100.", system.volume,
                       {"level": i, "app": s}, ("level",), True),
        "office_add_slide": Tool("Add a bulleted slide (points split by ;) to the open presentation.",
                                 office_edit.add_slide, {"title": s, "points": s}, ("title",), True),
        "office_restyle": Tool("Recolour the open presentation in a built-in style.",
                               office_edit.restyle, {"style": s}, ("style",), True),
        "office_add_text": Tool("Add a heading or paragraph to the end of the open Word document.",
                                office_edit.add_text, {"text": s, "heading": BOOLEAN}, ("text",), True),
        "office_format": Tool("Format a selection with bold, italic, underline or size in points.",
                              office_edit.format_selection, {"effect": s, "size": i}, ("effect",), True),
        "office_range": Tool("Excel range from start to end (A1 notation). Select or calculate sum, average, "
                             "count, minimum or maximum. Only supply a destination to insert a requested formula.",
                             office_edit.excel_range, {"operation": s, "start": s, "end": s, "destination": s},
                             ("operation", "start", "end"), True),
        "office_find": Tool("Select the first literal phrase in Word.", office_edit.word_find,
                            {"text": s}, ("text",), True),
        "office_sheet": Tool("List Excel sheets or activate one by exact name.", office_edit.worksheet,
                             {"name": s}, (), True),
        "office_counts": Tool("Count words and pages in the open Word document.", office_edit.word_counts, {}),
        "office_table": Tool("Append a blank table to the open Word document.", office_edit.word_table,
                             {"rows": i, "columns": i}, ("rows", "columns"), True),
        "office_design": Tool("Apply named Word styles to the open document.", office_edit.design_word,
                              {"style": s}, ("style",), True),
        "office_slide": Tool("Show, read, retitle, move to position or duplicate a PowerPoint slide by number.",
                             office_edit.slide_action, {"action": s, "number": i, "title": s, "position": i},
                             ("action", "number"), True),
        "office_set_cell": Tool("Put a number or text in a cell of the open sheet.",
                                office_edit.set_cell, {"cell": s, "value": s}, ("cell", "value"), True),
        "office_total": Tool("Total a column of the open sheet.",
                             office_edit.total_column, {"column": s}, ("column",), True),
        "office_cite": Tool("List the sources of the open presentation's pictures.", office_edit.cite_pictures, {}),
        "office_chart": Tool("Excel table or column, line, bar, pie, area or scatter chart. Source is selection, "
                             "A1:B5 range or empty for used cells.", office_edit.add_chart,
                             {"source": s, "kind": s, "title": s},
                             approval=True),
        "office_slideshow": Tool("Start the open presentation's slideshow.", office_edit.start_slideshow, {},
                                 approval=True),
        "office_save": Tool("Save the open Office file where it already is.",
                            office_edit.save_open, {"app": s}, (), True),
        "set_timer": Tool("Ring after a number of seconds.", timers.set_timer, {"seconds": i, "label": s},
                          ("seconds",)),
        "set_alarm": Tool("Ring at the next 24-hour HH:MM.", timers.set_alarm, {"time": s, "label": s}, ("time",)),
        "list_timers": Tool("List running timers and alarms.", timers.list_timers, {}),
        "cancel_timer": Tool("Cancel a timer by number; 0 is the only one, -1 is all.", timers.cancel_timer,
                             {"number": i}, ()),
        "understand_screen": Tool("Say what kind of screen is in front: error, sign-in, question, loading.",
                                  reading.understand_screen, {"handle": i}, ()),
        "find_on_screen": Tool("Say where the given text is on screen.", reading.find_on_screen,
                               {"text": s, "handle": i}, ("text",)),
        "wait_for_text": Tool("Wait until the given text appears on screen.", reading.wait_for_text,
                              {"text": s, "seconds": i, "handle": i}, ("text",)),
        "read_screen": Tool("Read the text visible in the window in front (OCR, kept in memory).",
                            reading.read_screen, {"handle": i}, ()),
        "describe_screen": Tool("Ask the local vision model what the screen shows.",
                                partial(reading.describe_screen, describe=describe),
                                {"question": s}, ()),
        "point_at": Tool("Click, double-click, right-click or hover where the given words are seen on screen.",
                         pointing.point_at, {"text": s, "action": s, "which": s, "handle": i}, ("text",), True),
        "drag_text": Tool("Drag from one piece of on-screen text to another.", pointing.drag_text,
                          {"source": s, "target": s, "handle": i}, ("source", "target"), True),
        "scroll_until": Tool("Scroll until the given text is visible.", partial(pointing.scroll_until, stop=stop),
                             {"text": s, "direction": s, "handle": i}, ("text",), True),
        "open_place": Tool("Open This PC or a drive in File Explorer.", explorer.open_place, {"place": s},
                           ("place",), moving),
        "open_item": Tool("Open the named or selected folder or document in File Explorer.", explorer.open_item,
                          {"name": s}, (), moving),
        "go_back": Tool("Go back in File Explorer or the window in front.", explorer.go_back, {}, approval=moving),
        "go_up": Tool("Show the parent folder.", explorer.go_up, {}, approval=moving),
        "new_folder": Tool("Create a folder where File Explorer is showing.", explorer.new_folder, {"name": s}, (),
                           True),
        "scroll": Tool("Scroll up, down, left or right.", partial(pointing.scroll, stop=stop),
                       {"direction": s, "notches": i},
                       ("direction",), moving),
        "system_key": Tool("Open the Start menu or task view.", pointing.system_key, {"key": s}, ("key",), moving),
        "watch_screen": Tool("Watch the window in front for words to appear or disappear, then tell the user or "
                             "click.", watches.watch,
                             {"text": s, "condition": s, "action": s, "minutes": i, "target": s}, ("text",),
                             lambda args: args.get("action") == "click"),
        "watch_download": Tool("Notify when each active download finishes or stalls.", watches.watch_download,
                               {"minutes": i}),
        "watch_condition": Tool("Notify once within an hour when battery is above/below a percentage or idle "
                                "time reaches a number of minutes.", watches.watch_condition,
                                {"condition": s, "threshold": i}, ("condition", "threshold")),
        "list_watches": Tool("Say what is being watched for.", watches.list_watches, {}),
        "stop_watching": Tool("Stop all screen watching.", watches.stop_watching, {}),
        "research": Tool("Cited background on a topic from Wikipedia.", research.research,
                         {"topic": s, "limit": i}, ("topic",)),
        "read_text": Tool("Read a document's text, or one page, slide or sheet (from 1).", reader.read_text,
                          {"path": s, "page": i}, ("path",)),
        "read_cell": Tool("Read one cell of an Excel or CSV file.", reader.cell, {"path": s, "cell": s, "sheet": s},
                          ("path", "cell")),
        "find_in_file": Tool("Find a phrase in a document and say where.", reader.find_in_file,
                             {"path": s, "text": s}, ("path", "text")),
        "count_words": Tool("Count the words in a document.", reader.count_words, {"path": s}, ("path",)),
        "undo": Tool("Undo the last things Jarvis changed that can be put back exactly (sound, brightness, theme, "
                     "window positions, display mode, an empty new folder, typed words, scrolling, closed tabs). "
                     "whole=true takes back everything the last order did.", undo_log.undo,
                     {"count": i, "whole": b}, (), True),
        "macro_start": Tool("Start recording what Jarvis does.", macros.start, {}),
        "macro_stop": Tool("Stop recording and save it under a name.", macros.stop, {"name": s}, ()),
        "macro_run": Tool("Replay a saved recording; each step still asks approval.", macros.run, {"name": s},
                          ("name",)),
        "macro_save_last": Tool("Save the last few things Jarvis did (count, or the whole last order) as a routine "
                                "under a name.", macros.save_last, {"name": s, "count": i}, ("name",)),
        "macro_list": Tool("List saved recordings.", macros.list_macros, {}),
        "macro_delete": Tool("Delete a saved recording.", macros.delete, {"name": s}, ("name",), True),
        "save_detail": Tool("Save one personal detail (name, email, phone, address) for filling forms; never "
                            "passwords or payment details.", details.save, {"field": s, "value": s},
                            ("field", "value"), True),
        "forget_detail": Tool("Forget one saved personal detail.", details.forget, {"field": s}, ("field",), True),
        "list_details": Tool("Say which details are saved; the values only when asked to show them.", details.list,
                             {"show": BOOLEAN}, (), lambda args: bool(args.get("show"))),
        "fill_form": Tool("Preview, then type, the saved details into the matching boxes of the form in front; "
                          "never presses a button.", filler.fill_form, {"handle": i, "confirm": BOOLEAN}, (),
                          lambda args: bool(args.get("confirm"))),
        "sort_downloads": Tool("Move loose files in Downloads into folders by type; previews first, never "
                               "deletes or overwrites.", sorter.sort, {"confirm": BOOLEAN}, (),
                               lambda args: bool(args.get("confirm"))),
        "undo_sort": Tool("Put the files from the last Downloads sort back.", sorter.undo, {}, approval=True),
        "save_layout": Tool("Remember where every window sits, under a name.", saved_layouts.save, {"name": s},
                            ("name",)),
        "restore_layout": Tool("Move open windows back to a saved layout.", saved_layouts.restore, {"name": s},
                               ("name",), True),
        "list_layouts": Tool("List saved window layouts.", saved_layouts.names, {}),
        "show_desktop": Tool("Minimise every window (Win+D).", layouts.show_desktop, {}),
        "switch_window": Tool("Switch to the next or previous window.", layouts.switch_window, {"direction": s}, ()),
        "rename_selected": Tool("Rename the item selected in File Explorer.", filing.rename_selected,
                                {"new_name": s}, ("new_name",), True),
        "recycle_selected": Tool("Move the selected item to the Recycle Bin (restorable).", filing.recycle_selected,
                                 {}, approval=True),
        "copy_path": Tool("Copy the selected item's full path.", filing.copy_path, {}),
        "open_latest_download": Tool("Open the newest download if it is a document or picture.",
                                     filing.open_latest_download, {}),
        "empty_recycle_bin": Tool("Empty the Recycle Bin permanently.", filing.empty_recycle_bin, {}, approval=True),
        "weather": Tool("Current weather in a city.", lookup.weather, {"city": s}, ("city",)),
        "define": Tool("What a word means.", lookup.define, {"word": s}, ("word",)),
        "focus_start": Tool("Mute the sound and run a focus timer.", focus.start, {"minutes": i}, ()),
        "focus_stop": Tool("End focus mode and restore the sound.", focus.stop, {}),
        "show_numbers": Tool("Label everything clickable with a number.", pointing.show_numbers, {"handle": i}, ()),
        "click_number": Tool("Act on a numbered label from show_numbers.", pointing.click_number,
                             {"number": i, "action": s}, ("number",), True),
        "make_presentation": Tool("Build a styled PowerPoint from an outline (JSON). Styles: "
                                  + ", ".join(office.STYLES), partial(office.make_presentation, files),
                                  {"path": s, "outline": s, "style": s, "pictures": BOOLEAN},
                                  ("path", "outline"), True),
        "make_document": Tool("Write a styled Word report from an outline (JSON).",
                              partial(office.make_document, files), {"path": s, "outline": s, "style": s},
                              ("path", "outline"), True),
        "make_spreadsheet": Tool("Build a formatted Excel table with totals and a chart from rows (JSON).",
                                 partial(office.make_spreadsheet, files), {"path": s, "rows": s},
                                 ("path", "rows"), True),
        "read_popup": Tool("Read the pop-up, dialog or notice on a window: its message and buttons.",
                           popups.read_popup, {"handle": i, "app": s}, ()),
        "close_popup": Tool("Close a window's pop-up with a button that only declines or postpones.",
                            popups.close_popup, {"handle": i}, (), True),
        "sound": Tool("Get, mute or unmute Windows audio or one active app by executable name.",
                      machine.sound, {"action": s, "app": s}, ("action",),
                      lambda args: args.get("action") != "get"),
        "theme": Tool("Switch Windows to dark or light mode.", machine.theme, {"mode": s}, ("mode",), True),
        "wifi_link": Tool("Read Windows Wi-Fi connectivity without making network requests.", machine.wifi_link, {}),
        "radio": Tool("Read Wi-Fi or Bluetooth, or set state on or off.", machine.radio, {"name": s, "state": s},
                      ("name",), lambda args: bool(args.get("state"))),
        "power_plan": Tool("Say the Windows power plan in use, or switch to saver, balanced or performance.",
                           machine.power_plan, {"plan": s}, (), lambda args: bool(args.get("plan"))),
        "display_mode": Tool("Extend or duplicate the display, or use one screen: main only or second only.",
                             machine.display_mode, {"mode": s}, ("mode",), True),
        "power": Tool("Sleep, shut down, restart, or cancel a pending shutdown.", machine.power, {"action": s},
                      ("action",), True),
        "screens": Tool("List the connected monitors.", screens.screens, {}),
        "move_window_to_screen": Tool("Move a window to the next, previous, left, right or main screen.",
                                      screens.move_window_to_screen, {"handle": i, "screen": s},
                                      ("handle", "screen"), True),
        "arrange_apps": Tool("Put two named windows side by side.", screens.arrange_apps, {"first": s, "second": s},
                             ("first", "second"), True),
        "media_key": Tool("Press a media key: playpause, nexttrack, prevtrack, volumemute, volumeup or volumedown.",
                           system.media_key, {"key": s}, ("key",), True),
        "browse": Tool(
            "Open a URL in an isolated browser. Actions are JSON steps with role/name, test_id or "
            "selector. Supported actions are click, fill, press, expect_text, expect_value and "
            "expect_visible.",
            host.browse, {"url": s, "actions": s}, ("url",), True),
        "save_page_text": Tool(
            "Save the visible text of a web page to a new .txt or .md file inside the workspace. "
            "Supply an http or https url and a workspace-relative path.",
            host.save_page_text, {"url": s, "path": s}, ("url", "path"), True),
        "run_command": Tool(
            "Run a command in the workspace. argv is a JSON array of executable and arguments.",
            host.run_command, {"argv": s}, ("argv",),
            lambda args: moving(args) or not routine_query(args["argv"])),
    }
    if local_vision and locate:
        tools["locate_click"] = Tool(
            "Locate and click a visible control by its label using the latest screenshot ID.",
            lambda snapshot, label: screen.locate_click(snapshot, label, locate),
            {"snapshot": s, "label": s}, ("snapshot", "label"), True)
    return tools
