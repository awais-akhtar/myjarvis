# Capability and recovery audit

The unit of observation is a requested behavior. A successful observation in one application does not establish general reliability. Source references use paths relative to src/jarvis. **Live** indicates a bounded desktop observation during this work. **Code** identifies an implementation without a new live acceptance test. **Partial** identifies a narrower implementation than the requested behavior. **Open** identifies a missing capability. These labels are not a completion percentage.

| ID | Requested capability | Evidence and remaining boundary |
|---:|---|---|
| 1 | Goal decomposition | Live — The desktop agent performed multi-step field entry and submission across two temporary Windows applications. |
| 2 | Dynamic replanning | Partial — Local Qwen generated replacement steps after a missing-file error. One proposal included an unsolicited editor close. Explicit document reads now stay within the reader. General replacement plans still require broader testing. |
| 3 | Root cause investigation | Live — agent/diagnosis.py reads probes first, ranks the causes the measurements support and tries a fix only for a supported cause. Four playbooks (network, slow computer, full drive, one program) and a microphone diagnosis use it. A fault with no probe is not diagnosed. |
| 4 | Reflection | Live — The solver identified the missing location from a real Windows file-read error. |
| 5 | Alternative approaches | Live — Browser reload and cache bypass ran in sequence. |
| 6 | Confidence estimates | Partial — Show repair confidence reports measured outcomes with Wilson intervals. Correlated trials limit interpretation. Cause rankings remain heuristic. |
| 7 | Contextual intent | Partial — agent/interpreter.py and corrections handle constrained follow-ups. |
| 8 | Constraints | Live — The workspace rejected a read of a controlled file in its parent directory. |
| 9 | Model routing | Partial — Model gateway and escalation depend on configured providers. |
| 10 | Independent evaluation | Live — Native geometry, a second browser and fresh audio reads verified selected results. |
| 11 | Hierarchical planning | Live — Nested groups retain their parent context. A local directory listing ran before the dependent document read. The planner limits each plan to six actions and three levels of groups. |
| 12 | Dependencies | Live — The file trial executed a declared prerequisite first. Unit tests also reject cycles, empty groups and missing prerequisites. |
| 13 | Parallel execution | Partial — CPU, storage and battery probes overlap. Foreground writes remain serial. |
| 14 | Checkpoints | Live — A three-step goal resumed at step two. The missing folder window was opened by the test harness. |
| 15 | Transactions | Partial — Undo tracks supported changes. Arbitrary external effects cannot be reversed. |
| 16 | Simulation | Partial — Preview routine projects reversible window states and marks unsupported effects unknown. It does not execute the routine. |
| 17 | Adaptive wait | Live — A delayed Windows message pump recovered inside the bounded wait. The original draft remained present. |
| 18 | Loop prevention | Live — A missing document triggered two reads. The task runner stopped when the replacement plan repeated the exhausted step. |
| 19 | Prioritization | Partial — Task priorities and interruption exist. No general preemptive scheduler. |
| 20 | Background tasks | Partial — WatchBoard, reminders and timers have separate lifetimes. |
| 21 | Screen fusion | Partial — OCR, UI Automation and vision are available. Their conclusions can disagree. |
| 22 | Change detection | Live — Successive screenshots of the same foreground window localized a changed region after a field update. A pixel difference alone cannot prove that an action succeeded. |
| 23 | Semantic controls | Live — Windows UI Automation resolved Edit, Button and CheckBox controls. Explorer, Paint and Settings exposed accessible controls. |
| 24 | Visual tracking | Partial — Fresh control resolution handles some movement. No continuous tracking. |
| 25 | Visual verification | Partial — Browser and repaint checks use fresh observations. Coverage varies by tool. |
| 26 | Loading | Partial — Screen signs and bounded waits distinguish selected loading messages. |
| 27 | Popups | Live — A native modal dialog blocked recovery. The assistant left both the dialog and the draft intact. |
| 28 | Multiple monitors | Partial — screens.py enumerates monitors. Single-display recovery tested. |
| 29 | Spatial reasoning | Partial — Numbered and relative pointing cover selected phrases. |
| 30 | Screen references | Live — A private opt-in screen index retrieved text from the second test window. The check stopped indexing afterward. |
| 31 | Health diagnostics | Live — CPU, memory, disk, uptime, startup programs and temporary files sampled locally by system_load, top_programs, startup_apps and temp_preview. |
| 32 | Crash recovery | Partial — Closed Calculator relaunched. Unsaved document recovery unverified. |
| 33 | Frozen windows | Live — Windows marked the disposable draft window as hung. Jarvis waited for the message pump to recover and verified responsiveness. The process resumed on its own. |
| 34 | Network diagnosis | Live — Router, name lookup, internet by address, proxy, adapter and Wi-Fi switch are each measured; the browser repair checks them before touching the page. Router and DNS failures were exercised against made-up Windows state, not by breaking this network. |
| 35 | Bluetooth | Partial — Radio control exists. Pairing and reconnection require device-specific evidence. |
| 36 | Sound | Live — Silent Python session recovered from zero and mute. Undo restored both states. Audibility untested. |
| 37 | Microphone | Live — Windows' microphone privacy switch, connected capture devices and a 0.5 second open of the input are read. The repair names the cause and never changes a privacy setting. |
| 38 | Printers | Partial — The default printer reported online, the spooler was running and the queue contained no jobs. Recovery of a blocked queue remains unverified. |
| 39 | Storage | Live — The installed storage probe previewed temporary data. The test deleted no user files. |
| 40 | Hardware health | Live — hardware_health reports drive health as Windows states it and the battery. Temperatures need vendor tools and are not read. |
| 41 | Continuous conversation | Code — Desktop follow-up loop uses local endpoint detection. |
| 42 | Interrupt | Partial — Stop signal tested. Live spoken interruption unverified. |
| 43 | Streaming recognition | Partial — Installed Vosk generated draft captions from synthesized audio. Whisper finalized the command. |
| 44 | Adaptive pauses | Code — Natural mode allows a longer pause for long utterances. |
| 45 | Echo cancellation | Partial — Echo guard filters feedback. Waveform cancellation remains open. |
| 46 | Personal vocabulary | Partial — The vocabulary command persisted its hint across a store restart. Speech recognition with a personal hint remains untested with the microphone off. |
| 47 | Multilingual recognition | Open — Installed Whisper model is English-only. |
| 48 | Speaker enrollment | Open — No enrolled speaker verification. |
| 49 | Neural speech | Open — Windows speech rendering exists. A local neural voice was not verified. |
| 50 | Conversational corrections | Live — A typed follow-up corrected a minimize command for Character Map. Jarvis reversed the placement change and verified the restored window. Spoken interruption remains a separate check. |
| 51 | Episodic memory | Live — A reopened private store retrieved an earlier turn by subject. |
| 52 | Procedural memory | Live — A recorded two-window search ran again and both output files contained the expected results. |
| 53 | Failure memory | Live — Every tried fix is stored for 180 days with its cause and whether a fresh measurement said it worked; "show repair history" lists them. |
| 54 | Preferences | Partial — Explicit settings persist. Inferred preferences require validation. |
| 55 | Context retrieval | Live — Semantic and explicit lookup returned a corrected project fact after reopening the local store. |
| 56 | Application knowledge | Partial — Installed applications, aliases and observed controls. No complete per-app manuals. |
| 57 | Workflow learning | Partial — Recorder captures eligible Jarvis actions. |
| 58 | Correction | Live — Correcting a fact through the agent replaced the prior value in local retrieval. |
| 59 | Expiry | Live — A two-second temporary fact disappeared from listing and semantic retrieval. Permanent facts retain their original lifetime. This expiry applies to the fact store, not independent transcript copies. |
| 60 | Knowledge graph | Live — A query for Lighthouse traversed Beacon and returned the linked Harbour entry. |
| 61 | Discovery | Live — The local application catalog returned Notepad. |
| 62 | Capability detection | Partial — Tool discovery and UI controls do not enumerate every app-specific API. |
| 63 | Translation | Partial — The installed Qwen model and rules passed the 27 typed language cases after routing fixes. This small set does not establish general understanding. |
| 64 | Keyboard navigation | Live — Foreground-bound keyboard input passed twice in the native application and Explorer suites. |
| 65 | Cross-app transfer | Partial — Clipboard and application workflows support selected transfers. |
| 66 | Restoration | Partial — Layouts and window undo restore supported positions, not arbitrary app internals. |
| 67 | Browser interaction | Live — Chrome and Edge recovered a refused local landing page after a failed ordinary reload. |
| 68 | Adaptive mapping | Partial — Handles are resolved again on replay. No automatic migration of changed application semantics. |
| 69 | Pointer movement | Live — A guarded coordinate click and two custom-drawn visual target trials activated the expected controls. |
| 70 | Demonstration recording | Partial — Jarvis action recording exists. Global user activity is not recorded as training data. |
| 71 | Tool selection | Live — Application discovery and document reading ranked first in a live agent. In a separate 99-request evaluation, the expected tool ranked first 89 times and within the first three 96 times. |
| 72 | Composition | Live — A six-step task used Explorer, Calculator and Notepad. |
| 73 | Script generation | Partial — Model-supplied commands remain subject to tool policy. |
| 74 | Validation | Partial — Command and tool schemas constrain syntax. They cannot prove program behavior. |
| 75 | Isolation | Partial — Process restrictions and Windows jobs bound execution. They are not a general sandbox. |
| 76 | Workflow creation | Live — The agent recorded, saved, previewed and replayed a routine spanning two windows. |
| 77 | Events | Live — The active-window watcher notified the test when lighthouse appeared. A stale click trigger is rechecked before input. |
| 78 | Scheduling | Partial — Timers, local calendar and reminders. Proactive tips now wait for a five second pause in typing (util/idle.py). Other background work is not idle-scheduled. |
| 79 | File analysis | Live — The document index retrieved a temporary text file by content. The agent also read its contents from disk. |
| 80 | Clipboard history | Live — Windows clipboard history returned the earlier text after a transformation. All seven original clipboard formats were restored and compared byte for byte. |
| 81 | Briefing | Live — A local daily briefing returned an outstanding task from a private planner. |
| 82 | Conditional reminders | Partial — Battery thresholds and screen triggers produced local notifications. Idle-time reminders share the same cancellable watcher. Background conditions expire within one hour. |
| 83 | Workspace preparation | Live — A named routine focused two windows, filled each search and submitted both. The live check read the result from each application. |
| 84 | Workspace switching | Partial — User-initiated layout changes. Automatic context switching unverified. |
| 85 | Meeting preparation | Live — A local calendar event, its meeting location, a corrected project fact and an outstanding task appeared in the meeting brief. |
| 86 | Battery | Live — The battery probe returned a valid reading and a matching threshold generated a notification. The power plan remained unchanged. |
| 87 | Downloads | Live — Chrome and Edge each saved 4,102 bytes from a loopback origin. The watcher observed completion and the harness verified the final bytes. |
| 88 | Clipboard transformation | Live — Uppercase conversion changed the actual Windows clipboard text. Recall restored the prior sample. |
| 89 | Activity summary | Live — The activity summary counted an application discovery action in the private audit database. |
| 90 | Prediction | Code — While proactive tips are on, habits.py keeps app names and website hosts with the date and hour, and offers one seen on three days at this hour. It only offers; it never opens anything. Not yet judged against real use. |
| 91 | Stop | Live — A controlled stop signal prevented typing after Escape. |
| 92 | Risk policy | Live — A denied workspace write created no file. The modal-window test preserved a pending decision. |
| 93 | Undo | Live — Audio-session undo tested. Support depends on the operation. |
| 94 | State capture | Live — The recovery macro captured Character Map placement. After the second target proved unavailable, the first window returned to its original state. |
| 95 | Human intervention | Live — Focus moved to Notepad and Calculator input stopped. |
| 96 | Untrusted content | Partial — Prompts distinguish screen data from commands. No exhaustive adversarial evaluation. |
| 97 | Crash resilience | Partial — Cases persist. Recovery from interruption during an arbitrary write is unverified. |
| 98 | Regression tests | Live — The repeat runner executed two trials each of the browser, native, surface and visual suites. |
| 99 | Reliability measures | Live — Eight of eight repeated desktop suite runs passed. The application recovery harness also reported verified and unconfirmed outcomes separately. |
| 100 | Controlled improvement | Partial — App load recovery uses the requested application's measured history. Failed or held actions no longer train habits or enter a routine. Longitudinal accuracy remains unmeasured. |

## Application recovery observations

The Windows harness in `tests/live/application_recovery.py` used isolated instances of Character Map, Paint and About Windows. A later run added a stalled draft window and an owned modal dialog. In the original eleven trials, six restored minimized or displaced windows. A seventh restored a blank client area in Character Map. Three checks of visible windows supplied no evidence of a fault. A fourth check measured Character Map at 21 MB and 0% CPU during the observation interval. The assistant reported all four as unconfirmed. These trials measure window recovery and restraint on healthy controls. They do not estimate success across installed software.

The process probe selects the requested executable before limiting the results. Failed measurements invalidate earlier readings. An ambiguous window or missing sample blocks a load-based restart. An inconclusive follow-up contributes neither a success nor a failure to the repair history.
