# Architecture and execution model

[Project overview](../README.md) · [Evaluation record](live-results.md) · [Research plan](roadmap.md)

Jarvis separates interpretation, authorization, execution and observation. Each stage answers a different question. What did the speaker say? Which operation corresponds to that request? May the operation proceed? What changed after it ran? This separation allows an evaluation to identify the stage responsible for a failure.

## Runtime composition

[The application factory](../src/jarvis/app/factory.py) constructs a shared agent, model gateway, cancellation state, tool registry, control session and SQLite store. It also connects macro replay and the undo log to the agent. The command-line and desktop interfaces share the execution layer. The desktop adds microphone capture, speech playback, the orb, the tray and interactive approval dialogs.

| Source | Responsibility |
| --- | --- |
| [app](../src/jarvis/app) | Entry points, Tk event queue, user decisions, notifications and runtime composition |
| [agent](../src/jarvis/agent) | Request interpretation, planning, observation, recovery and cancellation |
| [models](../src/jarvis/models) | Provider adapters, local runtimes and tool-call decoding |
| [tools](../src/jarvis/tools) | Desktop interaction, document operations, browser access and system actions |
| [voice](../src/jarvis/voice) | Audio capture, recognition, speech synthesis and interruption |
| [security](../src/jarvis/security) | Network policy, process limits, Windows job objects and redaction |
| [storage](../src/jarvis/storage) | Persistent facts, reminders, preferences, history, usage and audit records |
| [config.py](../src/jarvis/config.py) | Provider selection, environment variables, paths and execution limits |

The factory injects tool implementations into the agent. Some command modules also import shared constants and helpers from the tool package. The [registry](../src/jarvis/tools/registry.py) associates each exposed operation with its callable, argument schema and approval rule.

## From speech to a request

The [desktop controller](../src/jarvis/app/desktop_app.py) runs capture and execution on worker threads. Workers send events to Tk through a queue. The interface reports status, displays transcript entries and returns user decisions to the worker.

1. The [recognizer](../src/jarvis/voice/recognition.py) requests mono 16-bit PCM at 16 kHz. Each 2,048-sample block covers 128 ms. Silero voice activity detection evaluates a rolling window of eight blocks. Retaining the recent audio preserves the onset of speech.
2. Local Whisper transcribes the completed turn. The capture interval, transcription time and model inference time contribute separately to response latency.
3. The [listening filter](../src/jarvis/agent/listening.py) checks for session termination and explicit application exit. Hands-free mode also checks recognized commands, timers, composition requests, macros and direct address. This is an intent filter. It provides no speaker authentication.
4. The desktop records accepted speech in the session transcript. Transcript review is opt-in across all modes. A standalone wake phrase arms the next turn without dispatching a command. Tool approval remains a separate decision.
5. Quick, Natural and Relaxed require four, six or eleven consecutive quiet blocks, respectively. This corresponds to approximately 0.51, 0.77 or 1.41 seconds before decoding. Uninterrupted audio approaching 30 seconds ends the session with an error to avoid acting on an incomplete utterance. Conversation mode waits through silence without issuing prompts.

A spoken stop during a reply follows a separate path. [Speech synthesis](../src/jarvis/voice/synthesis.py) and command execution can run a concurrent Whisper listener. A detected stop sets the shared cancellation event and reports the recognized phrase. The listener suppresses monitoring during replies that contain the stop word. Manual cancellation remains available. An interruption during capture, a spoken stop during playback and a normal idle timeout therefore require separate tests.

## Request routing

[Agent.run](../src/jarvis/agent/loop.py) normalizes the address and examines the request before invoking the general planner. The following distinctions explain why similar sentences can take different execution paths.

| Request class | Mechanism | Evidence available |
| --- | --- | --- |
| Several orders, a count or a wait | [Chain splitting](../src/jarvis/agent/chains.py) divides a sentence only where each piece is an order; dictated words stay whole. Steps run in order and stop at the first failed or unclear one | Per-step results and the number of the step that stopped |
| Follow-up no rule covers | [The interpreter](../src/jarvis/agent/interpreter.py) gives the model the window title, clickable items and recent orders, and accepts one action from a closed list, which passes through the usual approvals | The chosen action and its result. The choice itself may be wrong |
| Recognized navigation sequence | [Clause splitting](../src/jarvis/agent/intents.py) preserves quoted text. A sequence of eligible operations runs in order and halts on a reported failure | Individual tool results and the last targeted window |
| Direct task | Rules resolve commands, timers, personal requests, macros and named actions | Validated arguments and the operation’s return value |
| Unfamiliar phrasing | The [command router](../src/jarvis/agent/router.py) offers eligible command templates to a model and checks the returned slots | Selected template, grounded arguments and any rejected proposal |
| Named windows and controls | [Desktop planning](../src/jarvis/agent/desktop_plan.py) resolves visible windows and observed control references | Window identity, target scope and result checks |
| Document or application workflow | [Workflows](../src/jarvis/agent/workflows.py) and [routines](../src/jarvis/agent/routines.py) translate a request into known steps | Expected output, step results and file or application state |
| Open-ended action | The [task runner](../src/jarvis/agent/task.py) observes the desktop between steps and can request a revised plan | Window changes, blocking dialogs, completed steps and failures |

Planning defaults to enabled in environment-based configuration. `JARVIS_PLANNING=0` disables optional planning routes. Explicit routines and direct sequences retain their own execution paths. `JARVIS_MAX_STEPS` limits the model tool loop to 12 steps by default, with a permitted range of 1–100. The task runner separately allows one retry per failed step and up to two plan revisions. A manual handoff terminates automatic recovery.

The conversation model may use saved facts and previous requests to interpret references. A previous tool result can become stale as soon as the foreground application changes. Actions that depend on the present screen therefore need a current observation.

## Screen observation and targeting

The observation method depends on the request. Reading a paragraph, identifying a control and explaining an unfamiliar dialog require different evidence.

| Method | Input and output | Principal limitation |
| --- | --- | --- |
| Windows UI Automation | [Screen map](../src/jarvis/tools/screenmap.py) and [control session](../src/jarvis/tools/control_session.py) expose accessible names, roles, bounds and references | Some applications omit names or draw controls on a canvas |
| Windows OCR | [Reading tools](../src/jarvis/tools/reading.py) extract words and bounding boxes from a window image | Occlusion, scaling and repeated labels can obscure the target |
| Visual description | OCR runs at capture resolution. A thumbnail of the same frame and up to 1,800 characters of OCR text inform the vision model | Both inputs share the same source pixels. Agreement does not establish independent confirmation |
| Numbered targets | [Pointing tools](../src/jarvis/tools/pointing.py) label up to 60 eligible controls for 20 seconds | Labels can expire or lose validity after a layout or focus change |
| Model-guided click | [Screen session](../src/jarvis/tools/screen.py) estimates the location, refines it within a crop and compares available OCR and accessibility evidence | A plausible coordinate can still activate the wrong control |

For a screen description, the factory can use installed local Qwen assets independently of the primary conversation provider. The alternative description path uses a local Ollama endpoint. If the visual request fails and readable OCR lines exist, the interface can return the text with a notice. OCR content enters the prompt as untrusted data. A prompt instruction alone cannot guarantee that the model disregards misleading content.

The Qwen-specific `locate_click` tool requires approval. Multiple OCR matches or a substantial disagreement with the estimated position can prevent a click. A missing OCR match provides no corroboration. The screen session also checks window ownership, accessible labels where available and local image changes before input. Other paths, including ordinary pointer commands, have different checks.

For Explorer navigation, the [Explorer adapter](../src/jarvis/tools/explorer.py) can inspect shell state. A matching folder path supports a stronger conclusion than pointer movement alone. For document generation, reading back the intended content provides stronger evidence than the mere presence of a file.

## Authorization, execution and recovery

The agent checks cancellation, validates tool arguments, evaluates the approval rule, invokes the operation and records the outcome. The tool schema constrains argument types and required fields. Individual implementations enforce additional conditions on paths, windows and values.

- **Routine controls.** The desktop setting is initially off. Enabling it permits selected navigation, observation and read-only operations, and the typing and clicking of the writing and steering tools. General process execution and sensitive actions retain separate checks.
- **Allow everything.** A separate, unsaved setting answers every approval and transcript review automatically after one confirmation, except the request to use the escalation model. The [permission policy](../src/jarvis/agent/permissions.py) still denies what it denies, but its ask-everything tier no longer produces a prompt.
- **PowerShell.** The command router screens proposed scripts for relevance and structural errors. The [host action policy](../src/jarvis/tools/actions.py) compares the complete argument vector with an explicit list of routine queries. Extra flags or appended commands invalidate that match. A successful process exit establishes process completion. It cannot establish that the model chose the right operation.
- **Desktop access.** A locked or protected desktop requires user intervention. When a dialog blocks an application, a permitted dismissal can restore access. Sign-in, verification and consent may require the user to continue directly.
- **Cancellation.** The [stop controller](../src/jarvis/agent/stop.py) shares pause and stop state across operations. Pause takes effect at checkpoints. Running browser and Windows calls can return after a stop request. Cancellation cannot reverse completed side effects.
- **Undo and replay.** Supported operations record enough prior state for reversal. Replay passes through the usual tool approvals. Reversibility depends on the operation and the current state of its target.

## Information flow and retention

| Data | Handling |
| --- | --- |
| Speech | Ordinary command audio is processed locally. The explicit microphone test writes a recording and reports its location |
| Session transcript | The desktop maintains a visible log and the last accepted command in memory. The command-line `--remember` option persists conversation history |
| Local database | The [SQLite store](../src/jarvis/storage/store.py) contains audit outcomes, explicit memories, reminders, preferences, learned phrases, usage and briefing deliveries |
| Model context | Up to ten recent saved facts can enter the model context. Remote providers may receive user text, observations and tool results. Review endpoint configuration before processing private material |
| Images | Reading and visual targeting use in-memory images. Explicit screenshot commands create files. Model-facing screen capture has a provider-dependent approval rule |
| External resources | Browser tasks, weather, definitions, web research and image retrieval can generate network traffic even with local inference |
| Workspace | Workspace operations use the configured root. Explorer actions, process execution and application automation have different scopes. A process working directory alone does not isolate the process |

The desktop polls due reminders while idle. Delivery can be delayed while a task runs or the application is closed. The optional morning briefing uses a local-day delivery record to limit repeated notifications.

## Extension and testing

A new operation should use the existing registry and declare its arguments, approval conditions and observable result. A command alias belongs in the relevant parser. A new provider belongs behind the model gateway. A regression test should state what evidence would distinguish success from a plausible but incorrect response.

[Unit tests](../tests/unit) isolate routing and control behavior. [Live checks](../tests/live) exercise selected applications and hardware. The [evaluation record](live-results.md) identifies the conditions under which each result was obtained.
