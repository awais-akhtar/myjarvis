# Jarvis

Jarvis is a local-first voice and text assistant for Windows. It combines command rules, language models and observations of the window in use, and it acts on that window through the pointer, the keyboard and Windows interfaces. The author's central research question is how often a request produces the intended change in the application: an accurate transcript, a plausible plan and a successful click are separate pieces of evidence.

The strongest recorded results concern specific tasks with independently observable outcomes, such as reading text back from a saved Word document. Performance on unfamiliar applications and live speech varies with the interface, microphone and model. See [Limitations](#limitations).

[![Jarvis moves the pointer to Reports, selects Weekly and exports seven rows from a sample Windows dashboard](docs/media/jarvis-demo.gif)](docs/media/jarvis-demo.mp4)

The animation reconstructs one scripted trial on a sample dashboard; the [demonstration protocol](docs/live-results.md#dashboard-demonstration) states what it did and did not test.

| Document | Scope |
| --- | --- |
| [Architecture](docs/architecture.md) | Request routing, screen observation, execution policy and data handling |
| [Evaluation record](docs/live-results.md) | Test conditions, measurements, failures and reproduction commands |
| [Research plan](docs/roadmap.md) | Open questions, experimental design and acceptance criteria |

## Installation

[Download Jarvis 0.1.1 for Windows x64](https://github.com/awais-akhtar/myjarvis/releases/download/v0.1.1/Jarvis-Setup-0.1.1-x64.exe) or [view the release files](https://github.com/awais-akhtar/myjarvis/releases/tag/v0.1.1).

### With the installer (Windows x64)

1. Download and run `Jarvis-Setup-0.1.1-x64.exe`. For offline installation, place `Jarvis-App.zip` from v0.1.1 and [Jarvis-Vision.zip from v0.1.0](https://github.com/awais-akhtar/myjarvis/releases/download/v0.1.0/Jarvis-Vision.zip) beside the installer without extracting them.
2. Run the setup program and choose **Install and launch**. It is unsigned, so Windows may warn before running it.
3. Setup verifies the SHA-256 hash of each archive, extracts both to `%LOCALAPPDATA%\Programs\MyJarvis\0.1.1`, creates the Start menu entry **Jarvis 0.1.1** and starts the application.

Allow 6 GB of free space. The archives contain the application, Whisper speech recognition and the Qwen3-VL-2B model, so Python and Ollama are not required. If an archive is missing from the folder, setup tries to download it from the corresponding release.

The installed application keeps its data in `%LOCALAPPDATA%\MyJarvis\data` and uses `Documents\Jarvis` as its workspace. Setup does not copy data from an earlier installation. If the 0.1.1 folder already holds `Jarvis.exe`, setup only recreates the shortcut and starts it. There is no uninstaller: remove the program folder and the shortcut, and keep or delete the data folder separately.

The installer's self-check has passed. A real installation from it has not been tried.

### From source

Python 3.11 or later and an interactive Windows session are required. In PowerShell, from the repository root:

```powershell
.\scripts\Install-Jarvis.ps1
.\.venv\Scripts\python.exe scripts/download_whisper.py
.\.venv\Scripts\python.exe scripts/download_vision.py
.\.venv\Scripts\python.exe -m jarvis --check
.\scripts\Start-Jarvis.ps1
```

The first script creates a project-local virtual environment with the Windows, voice, browser and local-inference dependencies. The two download scripts fetch model weights and the llama.cpp runtime into `models` and `.runtime`; the vision download verifies checksums. The command-line entry point is `.\.venv\Scripts\jarvis.exe`. Browser automation uses Microsoft Edge when available; otherwise run `.\.venv\Scripts\python.exe -m playwright install chromium`.

`.\scripts\Set-JarvisAutostart.ps1 -Enable` (or `-Disable`) manages a sign-in shortcut for a source installation. To build the distribution, install PyInstaller in the environment, then run `.\scripts\Build-Jarvis.ps1 -IncludeModels -OutputDirectory dist\v0.1.1`, `.\.venv\Scripts\python.exe scripts\package_windows.py dist\v0.1.1` and `.\scripts\Build-Setup.ps1`. The packaging step uses the original v0.1.0 vision archive from `dist/v0.1.0` and expects licence texts in `dist\v0.1.1\notices`.

## First use

The application opens with the microphone off. Type `list windows` in the text field and press Enter to confirm that it responds, then select a listening mode.

| Mode | How to start | Behavior |
| --- | --- | --- |
| Conversation | **Start conversation**, or click the idle orb | Accepts successive orders and talk until stopped |
| One voice command | **One voice command** | Takes one utterance, then returns to standby |
| Hands-free commands | **Hands-free commands** | Acts only on recognized instructions, macros and speech that addresses Jarvis |
| Microphone test | **Test microphone** | Records eight seconds, reports the file path and plays it back |

Wait for **Listening** before speaking. **Hearing you** indicates detected speech and **Transcribing** indicates local Whisper processing (English). **Pause before reply** (Quick, Natural, Relaxed) sets how long a silence ends a turn; set it before starting. One uninterrupted utterance is limited to about 30 seconds. No mode identifies the speaker.

**Hide to orb** keeps Jarvis in the background; the orb and tray menus restore the window. Right-drag moves the orb.

### Stopping

| Control | Effect |
| --- | --- |
| "Stop", "stop listening", "that's all" | Ends the listening session |
| "Exit Jarvis", "quit Jarvis" | Closes the application |
| **Stop** button, or **Ctrl+S** | Cancels listening or the running task without speech recognition |
| Click the orb during a task | Pauses or resumes at the next checkpoint |
| Move the mouse, or press **Escape twice** | Takes control back at once (see below) |
| **Exit Jarvis** button or menu item | Closes the application |

**Ctrl+S** is registered globally, so it can intercept Save in other programs while Jarvis runs; the main window reports whether registration succeeded. A Windows call already in progress may delay cancellation, and completed actions are not reversed. A spoken reply that contains the word "stop" suspends voice interruption for that reply.

### Staying in control while Jarvis works

Five behaviours keep the person in charge of a task that acts on the desktop. All are local, and each can be switched off with an environment variable.

- **Taking over.** While Jarvis is acting, moving the mouse (about 30 pixels within a moment) or pressing Escape twice stops the task, and Jarvis says so. Windows marks every key press and pointer move sent by a program as "injected", so Jarvis's own gliding pointer and its own Escape presses never count, and no list of places where Jarvis moves the mouse has to be kept up to date. The two low-level hooks that read this mark are installed only by the desktop app, never by tests or scripts. Switch off with `JARVIS_TAKEOVER=0`.
- **Highlight.** Before Jarvis acts on a control, a click-through outline with the control's name is drawn around it, in its own process, so it can neither block a click nor take the focus. It follows the pointer setting (`JARVIS_POINTER=0` turns both off).
- **A look at the windows, not a screenshot.** When a step that opened or closed a window reports failure, the window list is read for up to three seconds. If the window is plainly there (or gone), the step is accepted and no retry or new plan, and so no extra model call, follows. Only this direction is trusted: a step that reports success is never failed because no title matched, since titles often differ from the name asked for ("open my computer" shows "This PC").
- **A few seconds to cancel.** Before a send, emptying the Recycle Bin, deleting files or entries, Jarvis says what it is about to do and waits three seconds. Saying "stop", pressing Ctrl+S or taking over cancels it, and nothing is changed. `JARVIS_COUNTDOWN=0` turns it off. It comes after the yes, never in place of it, and "allow everything" does not skip it.
- **Corrections.** "No, the other one", "I meant Chrome", "no, open Edge" or "actually open Edge" change the order just given. Jarvis first takes back what that order changed, when it can be taken back, then carries out the corrected order. A correction counts only within two minutes of an order that did something. Spoken while a task is still running, it stops the task and replaces it; a plain "stop" still ends everything.

Several orders in one breath ("open Notepad, write hello, then save it") already run back to back with no model call between steps when every part is a known order; a failed open or close in the chain is rescued by the window check above.

## Giving orders

Typed and spoken orders follow the same rules. Orders act on the window in use.

### Step by step

1. Say "open notepad".
2. Say "write a first line saying hello".
3. Say "give two line space", then "write a paragraph about teamwork".
4. Say "save it".

Each order may rely on the one before. Typing and clicking orders ask for approval unless **Allow routine controls** is on (see [Approvals](#approvals)). Other follow-ups:

| Purpose | Examples |
| --- | --- |
| Writing | "give a tab", "delete that" |
| Scrolling | "scroll down", "just a little bit", "more", "up a bit" |
| Choosing | "select profile Sam", "go in movies tab", "select the movie genre horror", "the second one", "the right side one", "no, the other one", "this one" |
| Switching | "open our notepad", "open my netflix tab", "type netflix url", "search it" |

### Chains, counts and waits

Several orders can be given in one sentence:

- "open notepad and write hello, then save it" runs three orders in sequence.
- "open notepad, write a first line saying hello, then give a tab".
- "scroll down three times" and "press enter twice" repeat an order.
- "wait two seconds" pauses; "scroll down twice, wait two seconds, then scroll up" combines both.
- "do that again" repeats the last order that did something.

A sentence is divided only where each piece is an order. Words being dictated stay whole, so "write salt and pepper" types all of it. After dictated words, a bare "and" or comma separates only a saving, new-line, blank-line or tab order; say "then" before any other order. A chain holds at most 12 orders and 24 steps, a count at most 10, and a wait at most 60 seconds. A chain stops at the first failed or unclear step and reports where. "Do that again" declines to repeat an order that can delete, close or send something.

### Orders no rule covers

An order that no rule matches may be put to the configured model with the window title, the clickable items and the last few orders. The model chooses from a short list of actions (click a listed item, type, press one of a fixed set of keys, scroll, open a program, switch window, ask, or do nothing). It can be wrong. "show numbers" followed by "open number 3" is the more exact way to choose. Controls that pay, agree to terms or sign in are left to the person.

## Approvals

Jarvis asks before actions that change something. Two settings, both off at every first start, reduce the prompts.

| Setting | Effect |
| --- | --- |
| **Allow routine controls** | Supported navigation and read-only orders, typing and clicking proceed without a prompt. Sensitive actions still ask |
| **Allow everything, never ask** | After one confirmation, removes all prompts and transcript reviews, including those for deleting, sending, shutting down and running commands. It is never saved: it ends when Jarvis closes. Sending a request to the optional larger model still asks |

The second setting is risky: a misheard word, or text on a web page read by a model, could trigger an action. Spoken permission rules such as "never touch Banking" or "disable power controls" still block actions while it is on, but "set permissions to ask everything" does not restore prompts.

**Review voice transcripts** shows each request before it is carried out. It is separate from action approval. Protected Windows screens and password prompts require the person.

## What can be asked

These are examples of supported forms. Results depend on the application, its accessible controls and the approval settings.

| Area | Examples |
| --- | --- |
| Explorer | "open folder Projects", "open this one", "go up", "go back", "new folder called Trip", "open my computer", "go to C drive" |
| Controls and pointer | "show numbers", "click the word Export", "hover over File", "click Save in Notepad", "move the mouse left 200", "double click it" |
| Reading the screen | "read my screen", "is there an error", "what do you see" |
| Watching | "scroll down until you see Contact us", "tell me when Download complete appears", "stop watching" |
| Windows | "open chrome", "put notepad and paint side by side", "save this layout as work", "restore layout work" |
| Browser | "open netflix", "search youtube for lofi music", "go to tab 3", "refresh", "open example.com in the test browser", "read this page" |
| Files | "create a folder called invoices", "copy todo.txt to invoices", "convert list.txt to PDF", "rename this file to report", "open the latest download", "sort my downloads by type", "find large files", "find duplicate files in my pictures", "back up my documents folder" |
| Documents and Office | "summarise report.docx", "what's in cell B7 of budget.xlsx", "find invoice in notes.docx", "make a 6 slide presentation about tea with sources", "write a report about saving energy", "total column B" |
| Search | "index my documents", "search my documents for budget", "research solar panels" |
| Planning | "add a task buy milk due Friday", "what's on tomorrow", "draft an email to sam@example.com about lunch", "remind me to stretch in 10 minutes", "list reminders", "morning briefing", "focus mode for 25 minutes" |
| Device and system | "set volume to 50", "next song", "turn on dark mode", "how many monitors do I have", "battery report", "what is slowing my computer", "ping test", "turn on the magnifier" |
| Utilities | "convert 5 km to miles", "what is 15 percent of 240", "what time is it in Tokyo", "generate a password", "define serendipity", "start the stopwatch", "add expense 500 for food", "add milk to my shopping list" |
| Recordings and recovery | "start recording", "stop recording and call it morning setup", "run morning setup", "undo that", "undo the last 3 things", "undo the sort" |
| Memory and history | "remember that I prefer tea", "what do you remember", "forget that I prefer tea", "start remembering my screen", "what did I copy earlier", "what did you do today" |
| Other | "start dictation", "are you working", "list my plugins", "turn on the living room light" |

Notes on the table. Email is only drafted. Plug-in (MCP) servers and Home Assistant need `mcp_servers.json` and `home_assistant.json`. Recordings replay with the usual approvals. Undo covers only changes whose prior state was kept; permanent deletion cannot be undone. Generated documents and research need review for accuracy, citations and image licences. Reminders are delivered only while Jarvis runs.

## Models

`JARVIS_PROVIDER` selects the provider. Without it, Jarvis uses `phi4-mini` through Ollama if a running Ollama holds it, otherwise the local Qwen files if present, otherwise a direct GGUF model.

| Provider | Configuration |
| --- | --- |
| `qwen` | Local Qwen3-VL-2B with the managed llama.cpp runtime (included in the installer) |
| `llama` | Direct GGUF inference; `JARVIS_GGUF_PATH` names the file, `JARVIS_GPU_LAYERS` applies to compatible builds |
| `ollama` | `JARVIS_MODEL`, optionally `JARVIS_BASE_URL` |
| `openai`, `anthropic` | `JARVIS_MODEL` and `JARVIS_API_KEY` |
| `compatible` | `JARVIS_BASE_URL`, `JARVIS_MODEL` and any key the endpoint requires |

An optional second model is set with `JARVIS_ESCALATION_PROVIDER`, `_MODEL`, `_BASE_URL` and `_API_KEY`. It is asked only after the first fails and the person approves. `JARVIS_PLANNING=0` disables optional planning, and `JARVIS_MAX_STEPS` (default 12) bounds the model's tool loop.

## Privacy and data

- Speech is recognized on the PC. The microphone test is the only feature described here that writes a recording.
- With a local provider, model processing stays on the PC. A remote provider receives the request, saved facts, tool results and screen observations, including window titles and item names.
- Weather, definitions, research, image retrieval, browser orders, plug-ins and Home Assistant use the network with any provider.
- Saved facts, reminders, preferences, audit outcomes and similar records are stored in the data folder: `%LOCALAPPDATA%\MyJarvis\data` for the installed application, `.jarvis` under the working directory from source, or `JARVIS_DATA_DIR`.
- Screen memory and clipboard history are off until requested. Screen memory keeps text for seven days, not pictures or passwords.
- `JARVIS_WORKSPACE` bounds the workspace file tools only. Explorer, browser, clipboard and system tools can act outside it.

The [architecture document](docs/architecture.md) gives details.

### Habits

With "turn on proactive tips", Jarvis also notes which apps and websites it opens at which hour. Only the app name or
the website's host is kept, with the date and hour, for 30 days, in `proactive.json` in the data folder: never a page
address, a file or what was said. After three days at the same hour it may offer "You usually open chrome around now";
it never opens anything by itself. "What do I usually open now" asks, and "forget my habits" erases the record.
Apps opened by hand, outside Jarvis, are not seen. With tips off nothing is noted.

## Editing by words, tabs, sending, routines, undo and memory

These were added after the spoken-session tests showed where a fixed set of rules ran out. Each was checked against a
test window of its own, and the limits below are the ones seen there.

- **Editing by words.** "Select the last sentence", "copy the second paragraph", "delete the last two lines",
  "replace budget with forecast". The whole text is copied once, the span is worked out in Python, and the caret is
  walked to it with arrow keys. The selection is copied back and compared before anything is changed; if it differs,
  nothing is touched. Sentences end at a full stop, a question mark, an exclamation mark or a line break.
- **Tabs and windows.** "Close the last three tabs", "close the other tabs" (middle click, one tab at a time, stopping
  when one will not close), "keep this on top", "split the screen between Chrome and Notepad".
- **Sending is confirmed.** Anything that would send, post or submit (a Send button, Ctrl+Enter, Enter in a chat
  window) is held, the words in the box are read back, and only a spoken yes sends. Anything else drops it. The
  setting "Allow everything" does not cover this on purpose. "Reply to him saying I will be late" opens the reply, types
  the words, and waits for the same yes.
- **Local text help.** "Translate this to French", "summarise what I selected", "make this more polite". The text goes
  only to the local model. The answer is placed on the clipboard, or typed over the selection if you add "and replace
  it". A small local model translates common languages acceptably and rarer ones poorly.
- **Routines.** "Remember that as netflix night" keeps what the last order did; "save the last five steps as setup"
  keeps a count; "do my netflix night routine" replays them, each step through the normal approvals.
- **Undo a whole chain.** "Undo all of that" takes back what the last order changed, newest first: typed words,
  scrolling, closed tabs and pinning. It stops at the first change that cannot be put back and says which. Typed words
  are erased by count, so they are only exact while the cursor has not moved, and not when the typing replaced a
  selection.
- **Memory with FAISS.** Every exchange, and every fact you ask Jarvis to remember, is indexed in the same SQLite file
  and searched with FAISS. "What did I ask you about the budget" and the order-understanding step both use it. The
  vectors are hashed words, word pairs and letter triples made on this computer, so no model is downloaded. It finds
  shared words and near spellings, not meaning: "scary" will not find "horror". Typed dictation and anything that
  looks like a password is never kept; "forget my history" clears the exchanges.

## Solving a problem rather than suggesting one

When an order fails, or when it is phrased as a goal ("solve the wifi problem", "get bluetooth working", "figure out why
the sound is off"), Jarvis no longer stops at an apology or a list of tips. It works the goal as a short experiment,
bounded to four tries and five minutes:

1. **Think.** The failure is read for its cause: a control that could not be found by name, the wrong window in front,
   a program that did not answer in time, a route Windows blocked, a program that was not open. Where no rule fits,
   the local model is asked for a cause and a next approach in a fixed answer shape.
2. **Try.** One of four approaches is chosen, never one that has already failed: a direct tool, the keyboard only, look
   at the screen and click what is seen by name or number, or another program or route. Each try acts one step at a
   time and reads the screen again before the next.
3. **Verify.** After every action the result is checked against the screen, not against the model's own claim. Goals of a
   known shape ("open X", "close X") are decided by an exact rule on the window titles; others by a yes or no from the
   model that sees the window titles, the visible controls and the visible text, and that must find every part of the
   goal true.
4. **Try another way.** What failed, and why, is carried into the next try. Success is stored in the FAISS memory, so a
   similar goal later starts from what worked.

Only sensitive actions interrupt: running commands, deleting, closing a window with unsaved changes, sending, saving over
files, changing permissions, and anything that looks like a password. Everything routine proceeds without asking. The
solver never presses pay, subscribe, accept or sign-in buttons, never gets past a human check, and stops at once when you
decline. If all tries fail, it says what was tried and why each failed; say "try another way" to continue from there.

### Diagnosing any problem

"Fix my computer is slow", "fix my internet is not working", "steam can't connect to the internet", "word keeps
crashing", "my disk is full" and "my microphone isn't working" run a measured repair: Jarvis reads the instruments, says
what it found and how sure it is, tries one reversible fix at a time, asks before closing a program, ending one without a
window, deleting temporary files or switching Wi-Fi or the network address (clearing the name cache needs no ask), and measures again before it says "Fixed". If the problem is
not there it says so and changes nothing. If it cannot measure whether a fix worked, it says that instead. "Show repair
history" lists what was tried and whether it helped, and "fix the same problem as last week" repeats the latest one.
"Check hardware health" reports the drives as Windows states them and the battery. "Switch to battery saver" changes
the Windows power plan after asking, and can be undone. How the checks work, and what was observed on a real machine, is
in `docs/problem-solving.md`.

### Repair and inspection tools

Eleven further tools give the solver (and you) something real to try. Spoken, they are: "flush the DNS cache",
"restart explorer" (asks first, because it closes File Explorer windows), "what programs start with Windows",
"what is using port 8080", "md5 checksum of C:/temp/a.zip", "read this aloud", "is the print spooler service running",
"restart the audio service" (asks first, and needs administrator rights), "show me recent errors", "find empty folders in
D:/work" and "compare D:/a with D:/b". The last two only report; nothing is deleted or copied. Each reports what it
verified, and "restart a service" says plainly when Windows refused.

Wrong turns are handled as well as failures. If an action lands in the wrong place (an unrelated window comes to the
front, or the wrong window had the focus), what that try changed is taken back first, as far as undo can: typed text
and scrolling are reversed, clicks and closed programs are not. A try that repeats an identical action, or whose tool
crashes, is ended and counted as one way that did not work. None of this makes the result guaranteed: Jarvis tells you
what it verified, and when it cannot verify, it says so rather than claiming success.

Limits found in testing, stated plainly. The local model is small. "Open the calculator" was solved and confirmed; a
two-part goal ("open the calculator and calculate 6 times 7") was not, within four tries and about three and a half
minutes. Verification is evidence from the screen, not proof, and a goal with no visible sign will be judged by the
model alone. The loop makes Jarvis slower on failure (20 to 60 seconds a try), which is the price of trying again.

## Everyday tools

About 140 further tools cover the small jobs a person does most days. They run on this computer, need no network and
no model, and say what they assumed.

- **Sums and dates (44):** percentages, tips, discounts, loans, compound and simple interest, savings goals, pay
  conversions, fuel cost, the grade needed in an exam, averages, primes, factorials, Roman numerals, number bases,
  colour codes, paper sizes, BMI, resting calories, heart-rate zones, running pace, wind chill, recipe scaling,
  cooking units, adding and subtracting clock times, age, week numbers, leap years, working days, Easter, the moon, star signs.
- **Text (22):** change case, reverse, slug, sort, remove repeats, number lines, find emails, links and numbers, most-used
  words, palindromes, anagrams, reading time, differences between two texts, JSON check, phonetic spelling, Morse,
  base 64, web-address encoding, checksums, placeholder text. With no text given, the copied text is used.
- **Things you keep track of (49):** water, sleep, weight, steps, mood, calories and exercise logs with summaries; saved
  notes, contacts, birthdays, subscriptions, bills, warranties, home inventory, bookmarks, gratitude, car entries and
  things lent or borrowed; plant watering, medication records, checklists. They live in one file in the data folder.
  Anything that mentions a password, PIN, security code or card number is refused, and removing an entry asks first.
- **Choices and calm (12):** pick for me, shuffle, teams, a gift draw whose pairings are copied rather than spoken, magic
  8 ball, rock paper scissors, an affirmation, a proverb, meal and workout ideas, breathing exercises, a stretch break.
- **About this computer (12):** processor, memory, graphics, printers, recent updates, scheduled tasks, USB devices,
  one environment variable (secret-looking names are not read out), a folder outline, the first lines of a text file
  (secret-looking files are refused), a CSV summary and a count of files by type.

"What tool could do X" and "what can you do" are answered by a tool finder that ranks every tool by its description and
an example sentence, so a tool you forgot about can still be found by describing the job.

Medication, health and money answers are records and rough arithmetic, not advice.

## Words that are not carried out

An order taken back ("don't close it", "never mind") is acknowledged and nothing is done. Jarvis declines spoken orders to wipe files or drives, and leaves paying, buying, accepting terms and signing in to the person. These are word patterns and cover common wordings only.

## Limitations

- Speech accuracy has been measured on small samples. Recognition of the current ordering phrases was tested with a synthetic voice, not the author's.
- The follow-up figures in the [evaluation record](docs/live-results.md#step-by-step-orders-19-december-2026) were measured with `phi4-mini`. Follow-up quality with the Qwen model that the installer supplies has not been measured.
- After one title is opened, "the second one" may select a menu button.
- Loose requests such as "I want something scary" can receive an unhelpful chat reply.
- "delete that" cannot detect that the cursor has moved since the text was typed.
- Some applications expose no control names; reading and clicking then depend on screen text or a model estimate, either of which can be wrong.
- Office automation was tested with one unactivated Office 2016 installation.
- The installer is unsigned, has no uninstaller and has not been tried as a real installation.
- Taking over, the highlight outline and the spoken correction path are covered by tests that feed made-up events and fake windows. They have not been exercised on a live desktop, because no test may drive the person's mouse or keyboard. The first real use is the check.
- The takeover hooks are handed every key press and pointer move system-wide while the app runs. They act only on Escape and on pointer movement, and read nothing else: no text is kept.
- The spoken correction listens through the same microphone loop as "stop", so it shares that loop's weaknesses: it can mishear, and a reply that Jarvis speaks aloud can be heard back.

## Attribution

Jarvis incorporates code adapted from OpenAgent for browser automation, network and process policy, Windows job objects, redaction, notifications and model-name normalization. The [OpenAgent license](OPENAGENT-LICENSE.txt) accompanies the source. Model weights and third-party assets have their own redistribution terms.
