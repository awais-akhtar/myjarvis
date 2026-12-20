# Evaluation record

[Project overview](../README.md) · [Architecture](architecture.md) · [Research plan](roadmap.md)

## Scope and interpretation

The recorded experiments examine speech recognition, command selection, desktop input and the state of the target application. Each measure has a different denominator. A workflow selection score counts requests mapped to the expected steps. A desktop trial counts runs that met an application-specific criterion. A unit test exercises a defined software behavior, often with simulated inputs.

The original desktop series began on 15 December 2026 on Windows 11 with a 1920 × 1200 display at 150% scaling and CPU inference. Later entries cover changes through 19 December and subsequent development checks. The original notes do not identify a revision for every trial. Results below preserve the recorded conditions and distinguish repeated trials from individual observations. They should not be pooled into a single reliability estimate.

## Dashboard demonstration

The [short video](media/jarvis-demo.mp4) presents one scripted trial on a temporary Windows dashboard. The fixture displayed sample analytics as pixels. Each instruction used the form “Click the word …” with one of three labels. The test parsed each instruction with the [command matcher](../src/jarvis/agent/commands.py) and passed the resulting arguments and the fixture window handle to the [pointing tool](../src/jarvis/tools/pointing.py).

| Target | Observed click within the window, in pixels | Independent result |
| --- | --- | --- |
| Reports | (86, 201) | The dashboard displayed a traffic report |
| Weekly | (902, 74) | The report switched to the seven-day series |
| Export | (886, 380) | The fixture wrote a temporary CSV file |

The test read back the day and visit count in every row. Daily values of 24, 36, 28, 52, 46, 65 and 82 summed to 333. The verification compared the ordered pairs with the input data, so a matching total alone would have been insufficient.

The silent video reconstructs the fixture from its rendered states, timestamped click events and sampled Windows pointer coordinates. The cursor, click rings, captions and progress indicator were drawn for presentation. The trial used scripted text and an explicit target window. It did not test microphone recognition, model planning or the approval interface. The fixture closed after the run.

## Current development checks

| Check | Observation | Limit of inference |
| --- | --- | --- |
| Unit discovery for the v0.1.0 conversation interface | 488 tests passed in 13.094 seconds | Includes simulated audio, application responses and wake-only turns in all three voice modes |
| Ruff on the changed voice and interface modules and navigation tests | Passed | Static checks do not measure interaction quality |
| Joint OCR and vision | Windows OCR extracted three lines from a synthetic error dialog. Local Qwen identified a full disk and the Retry and Cancel buttons | One constructed example, without a live application failure |
| Explorer state | A temporary Reports folder opened. Back restored the original path, which the check compared with the expected directory | One navigation sequence |
| Local routing | The final three requests produced a regional-format query, parent-folder navigation and numbered targets | The label request used a direct rule after the model selected an unrelated action. This was a development set |
| Process policy | The routine regional-format query returned Windows locale information. Appending a second command required review | One execution and one policy check |
| Synthetic speech | Whisper transcribed a drive-navigation sequence and detected an isolated stop in simulated microphone input | Synthetic speech excludes microphone placement, room noise and speaker variation |

The session interface displays listening, speech detection, transcription and playback states. The previous live status trace showed microphone buffers, two location actions, a window-list request, Back and a return to Ready. That trace omitted the transcript and cancellation source. It cannot distinguish a spoken stop from an orb click or a hotkey.

The variable-length recording check used synthesized Windows speech and local Whisper. It recovered a standalone stop and the complete 9.6-second question about planetary motion. A separate two-turn Qwen test initially routed a greeting to an action. After routing conversational remarks without tools, the model recovered the name Sam from the previous turn. Both are regression examples. Neither establishes reliable speech capture in an occupied room.

## Speech and interruption

| Input and period | Recorded result | Interpretation |
| --- | --- | --- |
| Eight-second microphone recording, 16 December | Whisper recovered all six words of “Jarvis, this is a test recording” after punctuation normalization | One phrase from one speaker |
| Spoken interruption, 16 December | One attempt timed out. A later trial recorded playback ending with cancellation set | The later result establishes a successful trial. Repeated interruption reliability remains unknown |
| Two synthetic Windows voices, 18 December | The recorded comparison identified 22 of 23 phrases with both voices | The recognizer sometimes rendered the wake name as “Javis” |
| Live microphone, 18 December | The first round recognized 4 of 8 phrases. After vocabulary prompting, three subsequent phrases matched. A later round contained little usable audio | Different phrase sets and signal levels prevent a controlled before-and-after comparison |
| Streaming | The local Qwen endpoint produced two incremental updates in one test. The orb transcript received nine updates in another | Both runs measured text delivery without speech playback |

The interruption listener can detect the assistant’s own voice. Replies containing the stop word disable the listener during playback. A valid speech-interruption trial therefore uses a reply that omits the trigger and records whether a manual control was used.

## Language models and command selection

The following evaluations used fixed requests. Developers revised parsing and prompts after inspecting failures. The revised scores describe regression performance on familiar inputs.

| Evaluation | Recorded outcome |
| --- | --- |
| 23 workflow requests, exact step comparison | Qwen3-VL-2B selected 19/23 in 35 seconds before the file-path check and 23/23 in 22 seconds afterward. Phi-4 Mini through Ollama initially selected 5/23 in 89 seconds |
| Expanded workflow set | Qwen selected 23/27 initially and 27/27 after changes to file-type resolution and apostrophe handling |
| 27 natural-language requests with clean phrase memory | Phi-4 Mini selected 23/27 and Qwen3-VL-2B selected 24/27. An earlier version of the evaluation recorded 12/27 for qwen2.5-coder:7b |
| Unconstrained planning | One Qwen planning experiment repeatedly returned an incomplete object. Other local models timed out, returned empty output, printed tool calls as text or chose an unsuitable operation |
| Conversational response time | Phi-4 Mini took 23 seconds to load in one series and 3–14 seconds for subsequent replies without tools |

Several failure mechanisms affected the observed scores. Some adapters ignored valid commands returned as text. Models also invented output paths, modified quoted text and interpreted ordinary questions as file requests. Grounding file names and literal values in the original request reduced these errors. One early model proposed an invalid script for a conversational question. The current router restricts command eligibility and validates the selected arguments.

## Desktop and browser trials

| Application or fixture | Recorded result | Measurement method or caveat |
| --- | --- | --- |
| Two-window desktop fixture | One initial failure, followed by 3/3 passes after the focus change. One additional model-assisted run passed | Fixture state recorded the query, toggle and result |
| Headless browser, native applications, application surfaces and custom-drawn targets | Each suite passed two repeat runs in the reliability runner | Suites covered a browser form, Notepad, Calculator, Explorer, Paint, Settings and a visual fixture |
| Edge and Chrome | The 16-run series recorded one early Edge focus refusal and no recurrence in the following 11 runs | A test server confirmed text entry and button activation. The checks used separate profiles |
| Visual fallback | Two failures before a retry change and 3/3 passes afterward | A full-screen Chrome window sometimes reclaimed focus. Some successful fixture clicks still yielded a negative visual-change signal |
| Browser text extraction | Two local page requests saved the expected text | An external search returned a human-verification challenge. The initial test incorrectly accepted the saved challenge page |
| Desktop navigation | Typed requests exercised This PC, C and D drives, Back, parent folders, folder creation, scrolling and Start | The run used command text. It did not measure microphone recognition |
| Visible text and numbering | Single, double and right clicks, scrolling to text, and a numbered Explorer target passed. The Explorer view exposed 56 labels | Horizontal scrolling and text-directed dragging lacked equivalent live evidence in this series |

The browser failure illustrates why file existence is an insufficient result check. The extraction tool subsequently recognized challenge pages and requested manual intervention. The external search remained incomplete under those conditions. Browser focus and loading time also affected outcomes. The focus implementation acquired a restore fallback, and the browser close check allowed up to ten seconds.

### Screen measurements

A single Explorer observation returned 215 accessibility controls in 0.11 seconds. Screenshot capture with OCR returned 63 lines in 0.46 seconds. These operations produce different representations. The timings cannot establish a general speed ratio across applications.

A separate fixture recorded 0.3 seconds for OCR and 0.9 seconds for a word-directed click. A local visual description took 42 seconds in an earlier configuration. The record does not establish the latency of the current combined description path. Overlapping windows can change the pixels visible to OCR and background watchers.

## Documents and Office

The Office host used an unactivated Office 2016 installation. Activation notices appeared as an embedded Word pane or as owned Excel and PowerPoint dialogs. The checks used dismissal controls where available. Some scripted runs supplied approval callbacks, so their elapsed times exclude human review.

| Series | Findings |
| --- | --- |
| Direct Office automation | Four runs passed for Word, Excel and PowerPoint. Tests examined saved files and, where applicable, their internal document content |
| Word planning | Three final runs in a five-run development series passed after routing, focus and blank-document handling changed. Three constrained free-form Word trials also passed |
| Qwen Office planning | Five runs of four cases passed after handling delayed activation dialogs. The checks read back Word and PowerPoint text and three Excel values |
| Phi-4 Mini Office planning, 17 December | The first run passed 1/4. A later run passed 4/4 after changes to workflow routing and text parsing. Individual cases took 12–25 seconds |
| Notepad and Paint, 17 December | Two attempts each failed all four cases. Outputs included an empty text file and an unreadable image |
| Application rerun, 18 December | Four Notepad and Paint cases passed at approximately ten seconds each. Word took 20 and 64 seconds, Excel 19 seconds and PowerPoint 20 seconds. The saved files were independently inspected |
| Subsequent Office rerun | Excel failed to save once and passed four later trials. The cause of the isolated failure remains unresolved |

Restored Notepad tabs, an unexpected save format in Paint, a small drawing canvas and transient focus changes contributed to the early failures. One earlier implementation wrote into a restored tab. Subsequent changes introduced a fresh-tab check, explicit file-type selection, canvas detection and input-event drags. Test sessions should remain separate from personal documents.

Other recorded trials produced a styled Word report, a charted spreadsheet and a presentation that accepted an added slide and a style change. An eight-slide presentation included five Wikimedia Commons images and took 57 seconds. Attribution fields were present, although several images were only loosely related. A research query for tea also retrieved a page about Téa Leoni. Citation presence and topical relevance require separate assessment.

## Other observed behaviors

- **Files and utilities.** A model-disabled run created, copied and renamed files, produced three PDFs, saved text in Notepad and obtained 12 from 7 + 5 in Calculator. The PDF check examined the signature only. Clipboard restoration covered text.
- **Device state.** Checks covered monitor count, wireless status, mute, brightness and theme restoration, side-by-side windows, and dismissal of a test privacy dialog. The host had one display. The series did not exercise display extension, radio switching, shutdown or restart.
- **Recovery and automation.** Volume undo, macro recording and replay, and three watcher conditions passed. A full-screen watch reported a change after 2.7 seconds. A Downloads preview counted 196 files without moving them.
- **Personal state.** Memory review displayed a temporary fact, and Windows accepted a test notification. Reminder persistence and once-per-morning scheduling had isolated tests. Delivery during an actual morning session remained unobserved.
- **Everyday tasks.** Recorded trials covered weather, definitions, layout saving, focus mode, file-path copying, renaming and recovery-bin placement of a scratch file. On 19 December, layout restoration returned two test windows to their expected positions, window switching changed focus, and a second desktop toggle restored minimized windows.
- **Deployment.** The orb and tray started and closed in a brief check. The autostart script passed a parser check. The test did not enable startup or establish behavior after sign-in.

## Reproduction

Run the following commands from the repository root after [installation](../README.md#installation). Ruff is a development dependency and must be available in the environment.

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests/unit -v
.\.venv\Scripts\python.exe -m ruff check src tests scripts
```

The next checks use a browser or the interactive desktop. Use a disposable test profile with no personal documents open. Desktop tests can move the pointer, change focus, write files and affect application session state. Review each script before running it.

```powershell
.\.venv\Scripts\python.exe tests/live/browser_headless.py
.\.venv\Scripts\python.exe tests/live/desktop_fixture.py --cross-window --model-cross-window
.\.venv\Scripts\python.exe tests/live/reliability.py --suites browser native surfaces visual --repeat 3
```

The [reliability runner](../tests/live/reliability.py) records each attempt, exit code and captured output. It accepts 1–20 repeats and enforces a 600-second timeout per attempt. Review reports under `artifacts/` before sharing because captured output can contain local information.

The following checks activate the microphone. Run them separately with a consenting speaker. The second check plays a reply and requires the speaker to say “stop” during playback.

```powershell
.\.venv\Scripts\python.exe tests/live/microphone.py --seconds 8 --expected "Jarvis, this is a test recording"
.\.venv\Scripts\python.exe tests/live/voice_interrupt.py
```

For a new result, retain the revision, host configuration, model identifier, exact input, approval mode, expected final state and independent observation. Report timeouts, user interventions and failed attempts alongside passes. The [research plan](roadmap.md) specifies further evaluation priorities.

## Twelve added features (19 December 2026)

The features were added as new modules and connected through `tools/extras.py` and `agent/extra_commands.py`.
At that time, 596 unit tests and lint passed.

Tried on this PC, with approvals denied unless noted, and a throwaway data folder:
- Self-check: 8 of 8 probes passed (microphone, voice engine, model, screen reader, pointer, Office, tools, data folder).
- Document index: indexed 27 files in 0.3 s; search cited `notes.txt, paragraph block 1`.
- Planner: task with a due day, event with an overlap check, agenda and next meeting all answered by rules.
- Activity log, permissions, tips status, plug-in list, home status and box finder answered; with nothing configured
  the plug-in and Home Assistant replies explain how to set them up.
- Isolated Edge: opened example.com, read the page and listed its links; Edge was closed afterwards (no msedge left).
- Screen memory: sampled a real window, skipped an unchanged one, and deleted everything on request.
- Mail draft, test-browser open and dark mode each asked first and were declined by the test.

Not tried live: the voice loop with the echo guard on a real microphone, dictation typing, clipboard history on the
real clipboard, Home Assistant, a real plug-in server, the permission policy against a real denied app, proactive
tips firing, and the box finder on a window with no controls.

Clashes found and fixed while wiring: "quieter" and "set brightness" were taken by the new voice and smart-home
matchers; the smart-home and plug-in matchers now run after the core device commands and refuse device names that
use words the core commands own.

## Review and skill packs (19 December 2026)

Three agents reviewed the agent core, the tools and the app and voice layers and fixed the faults they found; five
agents added 40 skills. At that time, 708 unit tests and lint passed.

Run on this PC through the real agent, with approvals denied: calculator, unit and date questions, world clock, coin,
battery, drives, busy programs, network, ping, uptime, temp-file preview (nothing deleted), large and recent files,
folder sizes, stopwatch, shopping list, expense, pointer colour, picture info, window screenshot and Desktop
organise preview (nothing moved). Password, program closing and new tab asked first and were declined.

Not run live: zip and unzip, backup, the actual organise and temp deletion, closing a program, wallpaper, magnifier
and keyboard, image resize and PDF, pomodoro timers, and anything by real speech.

## Step-by-step orders (19 December 2026)

The author replayed a spoken-style script as text against a new Notepad file and a local practice film page in a separate Chrome profile. Speech recognition, a real streaming service and documents with existing content were not tested.

Writing lines, blank lines, a tab, a composed paragraph and saving produced the expected file. Choosing a profile, a tab, a genre and a title, playing, going back, choosing another title and switching between the two windows behaved as intended in the second run. The paragraph took about 35 seconds on the local model; most other orders took one to three seconds.

On a set of twelve follow-up orders, the local model (phi4-mini) chose correctly in ten. In the live run it once pressed an unrelated key for a vague request; keys are now restricted to a fixed list. The repair for "the second one" after a single click was not replayed live.

A later replay gave several orders in one sentence; each was carried out in order, in Notepad and on the practice page. On the twelve follow-up orders the other installed models scored lower (granite4:7b 7, qwen2.5-coder:7b 1) than phi4-mini (10), so the model was not changed. Numbered labels for several matches were covered by tests only. On a detail page with no list, "the second one" selected a menu button.

The application loads this model through Ollama, whereas the earlier checks ran it directly. Through Ollama the model answers in plain text, which the first version ignored (1 of 12). After that was corrected it scored 8 of 12, and a further replay with the application's own settings behaved as above, including "show me funny ones" selecting Comedy. These Ollama figures supersede the 10 of 12 for everyday use.

## Review and final replay (20 December 2026)

Three independent reviews of routing, on-screen actions and startup were followed by 816 passing unit tests. A live replay found that typing at 8 ms per character garbled text in Windows 11 Notepad; at 20 ms the paragraph was exact. Chained orders with counts and waits ran as intended. Of 27 orders spoken by a synthetic voice, 25 were transcribed into the intended action before two wordings were added; the author's own voice was not tested.

Known limitations: after one title is opened, "the second one" may select a menu button and not the neighbouring title; loose requests such as "I want something scary" can receive an unhelpful chat reply; "delete that" cannot detect that the cursor has since moved.

## Installer 0.2.0

The build in `dist/v0.2.0` consists of `Jarvis-Setup-0.2.0-x64.exe`, `Jarvis-App.zip` and `Jarvis-Vision.zip`. Its self-check, which verifies both archives, extracts them to a temporary folder and runs the bundled application's check with models, passed. A real installation, the first launch from the Start menu and a download from a release have not been tried; the 0.2.0 files are not published.

A later replay showed that 20 ms per character still garbled a few letters while the model was generating. The pace was returned to 40 ms, which trades speed for exact text; a paragraph therefore takes roughly 20 to 35 seconds.

In two further runs at 40 ms the paragraphs were exact, but one short line lost a single letter. Typing into Windows 11 Notepad should therefore be checked, not assumed.
