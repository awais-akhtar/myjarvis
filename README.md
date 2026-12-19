# Jarvis

[**Download Jarvis v0.1.0 for Windows x64**](https://github.com/awais-akhtar/myjarvis/releases/download/v0.1.0/Jarvis-Setup-0.1.0-x64.exe) · [Release notes and checksums](https://github.com/awais-akhtar/myjarvis/releases/tag/v0.1.0)

[![Jarvis moves the pointer to Reports, selects Weekly and exports seven rows from a sample Windows dashboard](docs/media/jarvis-demo.gif)](docs/media/jarvis-demo.mp4)

[Watch the 8.8-second video](docs/media/jarvis-demo.mp4) · [Read the demonstration protocol](docs/live-results.md#dashboard-demonstration)

In this scripted Windows trial, Jarvis located three visible labels and clicked them in sequence. The exported CSV contained all seven expected rows, totaling 333 visits. The animation reconstructs the run from measured pointer positions and dashboard events.

## Research scope

Jarvis is a Windows desktop assistant that accepts speech and text. It combines command rules, language models and observations of the active window. The central research question is how often a request produces the intended change in the application. An accurate transcript, a plausible plan and a successful mouse click each provide different evidence.

The strongest recorded results concern specific tasks with independently observable outcomes. Examples include reading text back from a saved Word document and confirming the active Explorer folder after navigation. Performance on unfamiliar applications and live speech varies with the interface, microphone and model.

| Document | Scope |
| --- | --- |
| [Architecture](docs/architecture.md) | Request routing, screen observations, execution policy and data handling |
| [Evaluation record](docs/live-results.md) | Test conditions, measurements, failures and reproduction commands |
| [Research plan](docs/roadmap.md) | Open questions, experimental design and acceptance criteria |

## Installation and first run

Run **Jarvis-Setup-0.1.0-x64.exe** and choose **Install and launch**. The unsigned installer downloads approximately 2.26 GB of application and model files, verifies their SHA-256 hashes and creates a Start menu entry. Allow 6 GB of free space. No separate Python or Ollama installation is required. For offline setup, place both release ZIP files beside the installer without extracting them.

The application opens the conversation and settings window with the microphone off. Use **Start conversation** to talk, **Stop** to end listening, **Hide to orb** to keep the assistant in the background, or **Exit Jarvis** to close it. The orb menu restores the window. The installed folder is `%LOCALAPPDATA%\Programs\MyJarvis\0.1.0`. Preserve the workspace and local data before removing the folder and its Start menu shortcut.

### Building from source

The [package manifest](pyproject.toml) specifies Python 3.11 or later. Desktop operation requires an interactive Windows session. The installer creates a project-local virtual environment and installs the Windows, voice, browser and local inference dependencies. Model weights require separate downloads.

Run the following commands in PowerShell from the repository root for a local Qwen and Whisper configuration.

```powershell
.\scripts\Install-Jarvis.ps1
.\.venv\Scripts\python.exe scripts/download_whisper.py
.\.venv\Scripts\python.exe scripts/download_vision.py
$env:JARVIS_PROVIDER = "qwen"
.\.venv\Scripts\python.exe -m jarvis --check
.\scripts\Start-Jarvis.ps1
```

The vision download verifies the model and projector checksums. It places the assets under `models/qwen3-vl-2b` and the Windows runtime under `.runtime/llama-cpp`. Whisper uses `models/whisper-small-en`. Model assets are excluded from version control.

Use the text field in the main window to test `list windows` before enabling microphone input. The command-line entry point is `.\.venv\Scripts\jarvis.exe`.

Browser automation uses Microsoft Edge when available. If a Chromium installation is required, run `.\.venv\Scripts\python.exe -m playwright install chromium`. Workflows that manipulate open Office documents depend on the installed desktop applications and their current dialog state.

## Voice operation

| Mode | How to start | Listening behavior |
| --- | --- | --- |
| Conversation | Select **Start conversation** or click the idle orb | Accepts successive commands and conversation until stopped, with no repeated spoken prompt |
| One voice command | Choose **One voice command** | Waits for one utterance and returns to standby after processing |
| Hands-free commands | Choose **Hands-free commands** | Filters for recognized instructions, known macros and direct address |
| Microphone test | Choose **Test microphone** | Records an eight-second sample, reports its path and plays it back |

**Listening** indicates an active input stream. **Hearing you** indicates detected speech. **Transcribing** indicates local Whisper processing. The **Pause before reply** setting controls how long a pause ends a turn. Choose **Quick**, **Natural** or **Relaxed** before starting. The safety limit for uninterrupted audio is approximately 30 seconds. During replies Jarvis monitors for stop where supported. Wait for Listening before giving the next request.

Conversation mode processes recognized speech without a transcript dialog by default. Enable **Review voice transcripts** before starting if the environment contains other speakers. Tool approvals apply separately. The other voice modes retain transcript review except for permitted routine operations. No speech filter authenticates a speaker.

### A navigation trial

1. Enable **Allow routine controls** if the trial should proceed without confirmation for supported navigation commands.
2. Click the idle orb. Wait for **Listening** and say “Open my computer.”
3. On successive turns, say “Go to C drive” and “Go back.” Check the Explorer address after each action.
4. Say “Stop.” Check for **Voice stop** and compare the last recognized command with the spoken phrase.

| Control | Expected effect |
| --- | --- |
| “Stop”, “Stop listening” or “That’s all” | Ends a listening session. The orb remains available |
| “Exit Jarvis” or “Quit Jarvis” | Closes the application when recognized as a command during a listening turn |
| Click during microphone capture or transcription | Requests cancellation |
| Click during task execution | Toggles pause at execution checkpoints |
| **Ctrl+S** or **Stop task / listening** | Requests cancellation independently of speech recognition |
| **Exit Jarvis** in the orb or tray menu | Closes the application without a voice command |
| Right-drag the orb | Repositions the overlay |

The global **Ctrl+S** binding can intercept Save in other applications. The main window reports whether registration succeeded. An operating-system call already in progress may delay cancellation. A spoken reply containing the word “stop” suppresses the interruption listener to avoid self-triggering. Use the menu or hotkey during such replies.

## Command reference

Examples describe supported request forms. Their outcomes depend on the active application, available controls and approval settings.

| Task | Example requests | Interpretation |
| --- | --- | --- |
| Explorer | “Open folder Projects”, “Open this one”, “Go up”, “New folder called Trip” | Uses the current folder or selection. An unclear selection can prompt for numbered targets |
| Visible controls | “Show numbers”, “Open number three”, “Click the word Export”, “Hover over File” | Resolves a numbered control or visible text. Labels expire and may change after navigation |
| Reading | “Read my screen”, “Is there an error?”, “What do you see?” | Requests OCR text, rule-based interpretation or a visual description, respectively |
| Scrolling and observation | “Scroll left a little”, “Scroll down until you see Contact us”, “Tell me when Download complete appears”, “Stop watching” | Searches the current view or starts a background watch |
| Windows | “Open Chrome”, “Click Save in Notepad”, “Put Notepad and Paint side by side”, “Save this layout as work”, “Restore layout work” | Uses window titles and exposed controls. Layout restoration skips closed windows |
| Editing and pointer input | “Type hello”, “Select all”, “Press Enter”, “Move the mouse left 200”, “Double click it” | Acts on the focused control or pointer location |
| Browser | “Open Netflix”, “Search YouTube for lofi music”, “Go to tab 3”, “Refresh” | May use the personal browser. Isolated browser workflows have separate state |
| Workspace | “Create a folder called invoices”, “Copy todo.txt to invoices”, “Convert list.txt to PDF” | Applies the workspace boundary to file and PDF tools |
| Explorer files | “Copy the file path”, “Rename this file to report”, “Open the latest download”, “Sort my downloads by type” | Uses the selected item or Downloads directory. Sorting provides a preview |
| Documents | “Summarise report.docx”, “What’s in cell B7 of budget.xlsx?”, “Find invoice in notes.docx” | Reads supported Word, Excel, PowerPoint, text and CSV content |
| Composition | “Make a 6 slide forest presentation about water”, “Write a report about saving energy”, “Total column B” | Creates a document or edits an open Office file. Generated material requires review |
| Research | “Research solar panels”, “Make a 6 slide presentation about tea with sources”, “Cite the pictures” | Retrieves reference material or image credits. Source relevance varies |
| Device settings | “Set volume to 50”, “Next song”, “Turn on dark mode”, “How many screens do I have?” | Depends on hardware, drivers and Windows permissions |
| Local utilities | “Convert 5 km to miles”, “What is 15 percent of 240?”, “Read my notes”, “What’s on my clipboard?” | Uses conversion, arithmetic, workspace or clipboard tools |
| Online utilities | “What’s the weather in London?”, “Define serendipity” | Contacts an external service |
| Macros | “Start recording”, “Stop recording and call it morning setup”, “Run morning setup” | Records supported Jarvis actions for replay. Each replayed action retains its approval policy |
| Recovery | “Undo that”, “Undo the last 3 things”, “Undo the sort” | Reverses supported changes where prior state is available. Permanent deletion cannot be undone |
| Personal information | “Remember that I prefer tea”, “What do you remember?”, “Forget that I prefer tea” | Stores and retrieves explicit facts. **Review memories** supports inspection and removal |
| Time management | “Remind me to stretch in 10 minutes”, “List reminders”, “Morning briefing”, “Focus mode for 25 minutes” | Uses local reminders, timers and preferences. Delivery requires a running session |

Document templates also cover meeting notes, checklists, invoices, agendas, structured data, email drafts and project plans. [Workflow definitions](src/jarvis/agent/workflows.py) and [templates](src/jarvis/agent/templates.py) specify the available forms. Generated presentations and reports may include external material. Review citations, image relevance and licensing before distribution.

## Model selection

An explicit `JARVIS_PROVIDER` takes precedence. Otherwise the application checks for the configured default Phi model in Ollama, then installed local Qwen vision assets, then direct GGUF inference. The final option requires accessible model weights.

| Provider | Configuration |
| --- | --- |
| `qwen` | Local Qwen3-VL-2B with the managed llama.cpp runtime |
| `llama` | Direct GGUF inference. Set `JARVIS_GGUF_PATH` for a specific file and optionally `JARVIS_GPU_LAYERS` for a compatible build |
| `ollama` | Set `JARVIS_MODEL` and optionally `JARVIS_BASE_URL` |
| `openai`, `anthropic` | Set `JARVIS_MODEL` and `JARVIS_API_KEY` for the selected service |
| `compatible` | Set `JARVIS_BASE_URL`, `JARVIS_MODEL` and any key required by the endpoint |

For example, direct Phi inference can use an existing GGUF file. Replace the example path with the installed file.

```powershell
$env:JARVIS_PROVIDER = "llama"
$env:JARVIS_GGUF_PATH = "D:\models\phi.gguf"
.\scripts\Start-Jarvis.ps1
```

The optional secondary model uses `JARVIS_ESCALATION_PROVIDER`, `JARVIS_ESCALATION_MODEL`, `JARVIS_ESCALATION_BASE_URL` and `JARVIS_ESCALATION_API_KEY`. Escalation requests require approval. A remote primary provider can receive conversation context, saved facts and tool results during ordinary operation.

## Operational boundaries

**Allow routine controls** permits specified navigation, inspection and read-only queries. It does not authorize arbitrary scripts. Transcript review and tool approval occur at different stages. A reviewed transcript can still produce an approval dialog. Protected Windows desktops and credential prompts require direct user interaction.

`JARVIS_WORKSPACE` sets the root for workspace tools. Explorer, clipboard, browser and system tools can act outside that directory. `JARVIS_DATA_DIR` defaults to `.jarvis` under the working directory. The [architecture document](docs/architecture.md) describes data retention, provider access and cancellation.

## Deployment and attribution

The optional sign-in shortcut is managed by `.\scripts\Set-JarvisAutostart.ps1 -Enable` and `-Disable`. The portable build requires PyInstaller in the project environment. `.\scripts\Build-Jarvis.ps1` rebuilds `dist\Jarvis`. The `-IncludeModels` switch copies local model assets into the distribution. Preserve any user data in the output directory before rebuilding.

Jarvis incorporates code adapted from OpenAgent for browser automation, network and process policy, Windows job objects, redaction, notifications and model-name normalization. The [OpenAgent license](OPENAGENT-LICENSE.txt) accompanies the source. Model weights and third-party assets have separate redistribution terms.
