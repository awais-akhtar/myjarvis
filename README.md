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

1. Download and run `Jarvis-Setup-0.1.1-x64.exe`. For offline installation, place `Jarvis-App.zip` and `Jarvis-Vision.zip` from the same release beside the installer without extracting them.
2. Run the setup program and choose **Install and launch**. It is unsigned, so Windows may warn before running it.
3. Setup verifies the SHA-256 hash of each archive, extracts both to `%LOCALAPPDATA%\Programs\MyJarvis\0.1.1`, creates the Start menu entry **Jarvis 0.1.1** and starts the application.

Allow 6 GB of free space. The archives contain the application, Whisper speech recognition and the Qwen3-VL-2B model, so Python and Ollama are not required. If an archive is missing from the folder, setup tries to download it from the v0.1.1 release.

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

`.\scripts\Set-JarvisAutostart.ps1 -Enable` (or `-Disable`) manages a sign-in shortcut for a source installation. To build the distribution, install PyInstaller in the environment, then run `.\scripts\Build-Jarvis.ps1 -IncludeModels -OutputDirectory dist\v0.1.1`, `.\.venv\Scripts\python.exe scripts\package_windows.py dist\v0.1.1` and `.\scripts\Build-Setup.ps1`. The packaging step also expects licence texts in `dist\v0.1.1\notices`.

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
| **Exit Jarvis** button or menu item | Closes the application |

**Ctrl+S** is registered globally, so it can intercept Save in other programs while Jarvis runs; the main window reports whether registration succeeded. A Windows call already in progress may delay cancellation, and completed actions are not reversed. A spoken reply that contains the word "stop" suspends voice interruption for that reply.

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

## Attribution

Jarvis incorporates code adapted from OpenAgent for browser automation, network and process policy, Windows job objects, redaction, notifications and model-name normalization. The [OpenAgent license](OPENAGENT-LICENSE.txt) accompanies the source. Model weights and third-party assets have their own redistribution terms.
