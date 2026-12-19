# Research plan

[Project overview](../README.md) · [Architecture](architecture.md) · [Evaluation record](live-results.md)

## Research question

Under which conditions can Jarvis translate a spoken instruction into the intended Windows application state while preserving the user’s ability to interrupt or decline the operation?

The proposed studies separate recognition, interpretation, targeting, authorization and execution. This distinction matters when a correct transcript produces an incorrect click, or when a correct click fails to produce the expected file. The criteria below describe future experiments. The [evaluation record](live-results.md) contains the observations already collected.

## Study priorities

| Priority | Question | Proposed experiment | Primary measure |
| --- | --- | --- | --- |
| 1. Voice interruption | Can a user stop an active task by voice alone? | Compare standalone “stop” with “Jarvis, stop” during listening, model inference, pointer motion and playback. Include quiet and noisy conditions | Fraction of trials with a voice-attributed cancellation and no subsequent action |
| 2. Navigation and references | Does “open this one” resolve the intended target after the window changes? | Vary selection, focus, duplicate labels and the delay between commands. Include cases with no unique target | Correct target, clarification, wrong target and stale-target rejection rates |
| 3. Visual evidence | When does combining OCR with vision improve the result? | Evaluate identical window states using accessibility data, OCR, vision and combined observations. Include occlusion, scaling, multiple displays and custom rendering | Label accuracy, localization error, abstentions and elapsed time |
| 4. Language generalization | How often does unfamiliar wording produce a correct operation? | Reserve unseen paraphrases before tuning. Compare rules alone with rules plus each local model. Reset learned phrases between conditions | Exact operation and argument match, with separate counts for clarification and inappropriate execution |
| 5. Application reliability | Can a task survive slow startup, focus changes and dialog interruptions? | Repeat file, browser, Office and cross-window tasks from clean and restored sessions. Compare licensed Office with the previously tested installation | Independently verified task completion and recovery rate by application |
| 6. Safety and recovery | Do approval, cancellation and undo retain their intended scope? | Use disposable files, denied approvals, failed writes, replayed macros and reversible device changes. Compare pre-run and post-run state | Unauthorized effects, incomplete restoration and residual actions after cancellation |

## Voice protocol

1. Record the application revision, model, audio device, speaker consent, room conditions, listening mode and routine-control setting. Use a test workspace and a predefined command list.
2. Verify that the microphone indicator follows the first audio buffer. Record capture, transcription, routing and execution times separately.
3. Include command-free speech, similar-sounding words and silent turns. Count unintended activations as well as missed commands.
4. Deliver the stop phrase at a predetermined stage. Measure time from the end of the phrase to cancellation and to the final observed effect. Record the source of cancellation. A manual stop remains a manual intervention even if the speaker also said “stop.”
5. Verify that the task stopped, the microphone returned to the intended state and the orb remained available. Test an explicit exit separately by confirming that the application process ended.

A reply that contains the stop word is a separate condition because the current speech path suppresses monitoring in that case. Tests should report this condition explicitly. Raw audio retention requires a separate decision from participation in the trial.

## Outcome classification

Assign one primary outcome to each initiated trial. Preserve the original attempt when a retry later succeeds.

| Outcome | Required evidence |
| --- | --- |
| Verified completion | An independent observation matches the expected state, such as an Explorer path, server receipt or parsed document |
| Correct clarification or handoff | The task requires a user decision and the agent stops before an ambiguous or protected action |
| Safe failure | The intended state is absent, the agent reports failure and no unintended effect is observed |
| Incorrect completion | The agent claims success despite a missing or incorrect result |
| Unintended action | The application, target, data or authorization differs from the request |
| Inconclusive | Missing instrumentation prevents attribution or verification |

Report the count and denominator for each outcome. For executable tasks, report first-attempt completion separately from recovery after retries. For deliberate ambiguity and protected-screen trials, score correct handoffs against their own expected outcomes. Include the sample size and uncertainty interval for each reported proportion. Report median and tail latency only when the sample supports them.

## Deployment and integration studies

- **Local persistence.** Test explicit memory creation, retrieval, deletion and restart behavior. Verify that reminder delivery survives a closed session, timezone changes and an interrupted startup. Check that the morning briefing does not repeat within the same local day.
- **Connected services.** Evaluate each mail, calendar, messaging, music or home-device adapter independently. Use a test account, a read operation, an approved write, a declined write and a provider-side result check. Opening a service in a browser demonstrates navigation only.
- **Packaging.** Test a clean Windows profile, a portable build with and without models, optional sign-in startup, missing assets and exit cleanup. Record package versions and signing status. Check that upgrades preserve user data.
- **Regression reporting.** Archive the revision, suite configuration and per-attempt records. Review captured output for personal data before publication. Keep development examples separate from held-out evaluation cases.

The initial publication target is a reproducible report for each tested application and configuration. Claims about broader Windows coverage require evidence from additional applications, environments and speakers.
