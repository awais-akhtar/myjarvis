# Investigating a recurring problem

Jarvis keeps one open case in the local assistant database. A case records the original question, up to 16 recent observations and suggestions, and an optional baseline for PC performance. The dashboard exposes examples under **Workspace → Solve**. Select an example to edit it before sending.

| Spoken request | Result |
| --- | --- |
| Help me solve why my video calls freeze | Opens a case and starts an autonomous attempt in the desktop app |
| Start a case, my video calls freeze | Opens an advisory case without starting desktop work |
| Case update, the same call works on my phone | Adds an observation and asks for a revised check |
| That didn't work | Records a failed attempt and requests an alternative |
| Diagnose my PC | Samples CPU usage, memory usage and free space on the home drive |
| Check my PC again | Compares the new readings with the first sample |
| Resume my case | Displays the goal, status and six recent entries, including after restart |
| Rethink my case | Requests another suggestion |
| That fixed it | Marks the case solved and retains it for review |
| Forget my case | Removes the case record and allows a new case |

The assistant supplies recent evidence to the configured language model. A remote provider can receive this context. Exclude credentials and private identifiers from case descriptions. Clearing the case does not clear the visible conversation or a remote provider's records.

Advisory mode cannot invoke desktop tools. Say “solve it yourself” to start autonomous work on the saved goal. A single resource sample describes a moment in time. It cannot establish a root cause. The comparison reports percentage-point changes for CPU and memory and GiB for free space.

## Autonomous recovery in the desktop app

“Help me solve” and “help me fix” start an active case. Use “start a case” for advice first and “solve it yourself” to authorize work on the saved goal. Review the goal before resuming an older case. “Rethink my case” requests advice. The assistant can act on a single saved goal at a time.

| Example | Evidence used |
| --- | --- |
| Fix my audio | Windows mute and output volume readings. A zero level triggers a request for 20 percent. If the reading stays at zero, Jarvis tries the volume-up key. Unmuting above 50 percent requires approval. |
| Fix my screen is too dim | The built-in display's brightness reading. Below 60 percent, Jarvis requests 60 percent and can try a relative increase if the first change fails. |
| Help me fix Bluetooth is off | Radio state before and after an approved change. This check cannot confirm pairing. |
| Solve open Notepad | The observed window title. More complex goals can use visible controls and local model assessment. |

The general solver allows up to four approaches per subgoal and checks the elapsed time between attempts. Screen verification is fallible, particularly for applications with sparse accessibility data. An output volume reading cannot establish that a speaker works. A one-off device check preserves an unrelated open case.

### Live hardware checks

The local Windows test used a temporary assistant database and submitted text requests through the desktop agent. The audio endpoint started muted at zero for the test. Jarvis raised the volume to 20 percent, observed that mute was still active, and unmuted the endpoint. Brightness increased from 30 to 60 percent. After approval, Bluetooth changed from off to on. The harness restored and rechecked the original settings. These observations establish Windows state changes. They do not measure acoustic output, panel luminance or Bluetooth pairing.

Wi-Fi carried the active connection and remained enabled throughout the test. “Fix my Wi-Fi” matched Windows connection profiles to active physical wireless adapters. Windows reported internet access. No external probe, disconnection or reconnection was performed.

## Diagnosing and repairing any problem

A repair is a measured procedure, not a guess. The engine in agent/diagnosis.py runs one fixed sequence for every kind of trouble: read the instruments, measure whether the problem is present, rank the causes the measurements support, try one reversible fix for the likeliest cause, measure again, and either stop with a verified result or move to the next cause. The sequence is written once; what differs between problems is a *playbook*, a plain description of the probes to read, the causes to weigh, the fixes to try and the measurement that decides success.

| Say | Playbook | What is measured | What may be changed (each asked first, except clearing the name cache, which is harmless) |
| --- | --- | --- | --- |
| Fix my internet is not working; Steam can't connect | Network | Wi-Fi switch and link, router, name lookup, internet by address, proxy, the program's crash log | Wi-Fi switch, a fresh address from the router, the name cache, a restart of the program |
| My internet is working but Chrome isn't opening websites | Browser | The network checks first, then the error page, a second browser and the page after reloading | Reloads only; a repaired connection is followed by reloading and reading the page |
| Fix my computer is slow | Slow computer | Processor, memory, free space, uptime, startup programs, temporary files, the heaviest programs | Closing the one program using the processor (twice sampled, never a Windows part or the local model, never forced when it has a window), deleting old temporary files |
| Fix chrome is slow; word keeps crashing | One program | Its memory and processor use, whether it responds, Windows' crash and freeze log | Waiting for it, then closing and reopening it |
| My disk is full | Full drive | Free space and temporary files | Deleting temporary files older than two days |
| My microphone isn't working | Microphone | Windows' privacy switch, connected devices, a half-second open of the input | Nothing: the cause is named and the setting left to you |

The older recoveries still run first when they match: a program that will not open, a frozen or off-screen window, sound, brightness, Bluetooth, printers and a browser error page.

Four rules keep the reports honest. First, if the measurement says the problem is not present, Jarvis says "I could not reproduce the problem" and changes nothing. Second, a fix is called successful only when a fresh measurement after a short wait agrees; where no measurement can decide (a crash that happens now and then, or a fault inside one program), the report says it cannot measure whether the fix worked. Third, a fix is tried once, at most four are tried, and a refused approval stops everything. Fourth, what was tried and whether it helped is stored for 180 days; a fix that worked before on this machine moves up the ranking, and one that kept failing moves down. "Show repair history" lists the latest five, and "fix the same problem as last week" runs the playbook of the latest recorded repair again.

### What the live checks found

The checks ran on this computer with a temporary assistant database and a guard that refused every change except the one under test.

* Read only: network, slow computer, full drive, microphone and hardware health each reported the true state (all healthy) and changed nothing. "Chrome is slow" reported that Chrome was not running.
* A real load: eight copies of a renamed command interpreter, each spinning one processor, took the computer to 50 percent processor use. Jarvis named them as the likely cause, found a gentle close impossible (they have no window), asked for permission to end that one program, ended it, waited two seconds and measured four percent. Nothing else was closed and the load was gone afterwards.
* A real browser: Chrome opened a page from a local server that returned an empty response. The network checks passed, Chrome's error was read, a second browser loaded the page, and a cache-bypassing reload restored it.
* Three defects were found by these runs and fixed: the first version offered to close the local language model and a 2.5 GB program although memory was plentiful; a measurement taken at the moment a program ended still showed the old load; and the first check read every instrument twice.

Limits. The router, name-lookup and Wi-Fi-switch repairs were exercised only against made-up Windows state, because breaking this computer's network on purpose was not appropriate. A fault inside a program that has no crash entry and no measurable load, such as a wrong setting, cannot be found by these probes, and Jarvis says so rather than guessing.

## Inspecting the desktop

### Windows application checks

Live tests used the local desktop agent with a temporary workspace, disposable windows and a guard restricting actions to the test applications. The test harness submitted text requests and read window states independently. No model response or desktop reading was substituted.

| Starting condition | Observation after the correction |
| --- | --- |
| Calculator displayed 91 before a request for 17 × 23 | The agent cleared the entry and the Calculator result control showed 391. |
| Standard Calculator evaluated 12 + 8 × 5 from left to right | The agent rejected the result. The equivalent input 8 × 5 + 12 produced 52 on attempt two. This rearrangement covers a leading addend followed by multiplication or division. |
| Notepad was minimized | Windows confirmed restore, maximize, minimize and a second restore. The temporary text file remained unchanged. |
| A Notepad filename contained the word Calculator | The installed-app lookup failed for Windows Calculator. The second request used Calculator and opened the app. A subsequent request did not launch another copy. |

### Live views

**Float this window** mirrors the active application in a resizable Windows thumbnail. A change to the source title closes the preview. **Magnify my cursor** replaces the mirror with a local lens. Move the pointer outside the lens and say **Freeze the lens**, then **Read the lens color** to obtain the center pixel in hexadecimal. **Resume the lens** resumes sampling. **Close the floating preview** releases the view. The views do not write screenshots to disk.
