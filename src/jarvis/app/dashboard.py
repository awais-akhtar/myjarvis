
"""Desktop dashboard. All execution remains in DesktopApp and its command router."""
import os
import tkinter as tk
from tkinter import ttk

from ..config import vision_assets_available
from .voice_orb import VoiceOrb

BG, PANEL, FIELD = "#080e19", "#101827", "#1b2940"
INK, MUTED, MINT = "#eff5ff", "#a3b5cf", "#66efcf"
EXAMPLES = {
    "Solve": ("Help me solve why my video calls keep freezing", "Fix my audio", "Fix my screen is too dim",
              "Diagnose my PC", "Solve it yourself", "Resume my case", "Forget my case"),
    "Desktop": ("Float this window", "Magnify my cursor", "Freeze the lens", "Read the lens color",
                "Resume the lens", "Close the floating preview"),
    "Word": ("Design this document in corporate style", "Insert a table with 4 rows and 3 columns",
             "Export the document as Report.pdf"),
    "Excel": ("Turn the selection into a table", "Make a line chart from A1 to B8 titled Sales",
              "Put the sum of B2 to B8 in cell B9"),
    "PowerPoint": ("Add a slide titled Overview", "Make this presentation midnight", "Duplicate slide 1"),
    "PDF": ("Combine one.pdf and two.pdf as both.pdf", "Extract page 1 from both.pdf as excerpt.pdf",
            "Rotate page 2 of both.pdf as rotated.pdf"),
}


def label(parent, text, color=INK, size=14, bold=False, **options):
    return tk.Label(parent, text=text, bg=parent["bg"], fg=color, anchor="w",
                    font=("Segoe UI", -size, "bold" if bold else "normal"), **options)


def button(parent, text, action, bg=FIELD, fg=INK):
    return tk.Button(parent, text=text, command=action, bg=bg, fg=fg, activebackground=MINT,
                     activeforeground=BG, disabledforeground="#77879b", bd=0, relief="flat",
                     cursor="hand2", padx=13, pady=9, font=("Segoe UI", -14, "bold"))


def build(app, pauses):
    root = app.root
    root.configure(bg=BG)
    root.option_add("*Font", "{Segoe UI} -15")
    top = tk.Frame(root, bg=BG, padx=20, pady=13)
    top.pack(fill="x")
    label(top, "J A R V I S", MINT, 19, True).pack(side="left", padx=(0, 24))
    button(top, "Hide to orb", root.withdraw).pack(side="right")
    bottom = tk.Frame(root, bg=PANEL, padx=18, pady=14)
    bottom.pack(side="bottom", fill="x")
    rail = tk.Frame(root, bg=PANEL, width=288)
    rail.pack(side="left", fill="y", padx=(18, 0), pady=(0, 15))
    rail.pack_propagate(False)
    app.orb = VoiceOrb(rail, app.orb_click, app.status)
    app.orb.pack()
    meter = tk.Canvas(rail, height=32, bg=PANEL, highlightthickness=0)
    meter.pack(fill="x")
    bars = [meter.create_line(26 + 7*i, 15, 26 + 7*i, 17, width=3, fill=MINT) for i in range(34)]
    levels = [0] * len(bars)

    def level(value):
        levels.append(value)
        levels.pop(0)
        for i, amplitude in enumerate(levels):
            h = min(15, 1 + int(amplitude * 50))
            meter.coords(bars[i], 26 + 7*i, 16-h, 26 + 7*i, 16+h)

    app.show_level = level
    app.conversation = button(rail, "Start conversation", lambda: app.record(navigation=True), MINT, BG)
    app.conversation.pack(fill="x", padx=18, pady=(8, 6))
    controls = tk.Frame(rail, bg=PANEL)
    controls.pack(fill="x", padx=18)
    pause = button(controls, "Pause", lambda: app.busy and app.agent.stop.toggle_pause())
    pause.pack(side="left", fill="x", expand=True)
    button(controls, "Stop", app.stop, "#482433", "#ffb5b9").pack(side="left", fill="x", expand=True, padx=(6, 0))
    stats = label(rail, "", MUTED, 13)
    stats.pack(side="bottom", pady=10)
    label(rail, app.settings.provider.upper(), MINT, 12, True).pack(pady=(15, 0))
    label(rail, app.settings.model, INK, 14, True, wraplength=250).pack()
    body = tk.Frame(root, bg=BG)
    body.pack(fill="both", expand=True, padx=18, pady=(0, 15))
    pages, tabs = {}, {}

    def select(name):
        for key, page in pages.items():
            page.pack_forget()
            tabs[key].configure(bg=FIELD if key == name else BG, fg=MINT if key == name else MUTED)
        pages[name].pack(fill="both", expand=True)

    for name in ("Command Center", "Workspace", "AI Core", "Voice", "Settings"):
        pages[name] = tk.Frame(body, bg=BG)
        tabs[name] = button(top, name, lambda key=name: select(key))
        tabs[name].pack(side="left", padx=1)

    def draft(text):
        app.entry.delete(0, "end")
        app.entry.insert(0, text)
        app.entry.focus_set()
        app.entry.selection_range(0, "end")

    home, work, core, voice, settings = pages.values()
    label(home, "Conversation", INK, 24, True).pack(anchor="w", pady=(5, 2))
    label(home, "", MINT, textvariable=app.status).pack(anchor="w", pady=(0, 12))
    quick = tk.Frame(home, bg=BG)
    quick.pack(side="bottom", fill="x", pady=(10, 0))
    for title, text in (("Read screen", "Read the screen"), ("Show numbers", "Show numbers"),
                        ("Open app", "Open Notepad"), ("Screenshot", "Take a screenshot")):
        button(quick, title, lambda t=text: draft(t)).pack(side="left", padx=(0, 6))
    app.log = tk.Text(home, state="disabled", wrap="word", height=4, width=30, bg=PANEL, fg=INK,
                      bd=0, padx=18, pady=15, spacing3=6, relief="flat")
    app.log.pack(fill="both", expand=True)
    app.send = button(bottom, "Send", app.submit, MINT, BG)
    app.send.pack(side="right")
    app.mic = button(bottom, "Speak once", app.record)
    app.mic.pack(side="right", padx=8)
    label(bottom, "Command", MUTED, 13, True).pack(side="left", padx=(0, 12))
    app.entry = tk.Entry(bottom, bg=FIELD, fg=INK, insertbackground=MINT, relief="flat")
    app.entry.pack(fill="both", expand=True, ipady=8)
    app.entry.bind("<Return>", lambda _: app.submit())
    for page, title in ((work, "Workspace"), (core, "AI Core"), (voice, "Voice"),
                        (settings, "Settings")):
        label(page, title, INK, 24, True).pack(anchor="w", pady=(6, 12))
    label(work, "Select a command to edit it before sending.", MUTED).pack(anchor="w")
    choices = tk.Frame(work, bg=BG)
    choices.pack(fill="x", pady=14)
    examples = tk.Frame(work, bg=BG)
    examples.pack(fill="x")

    def show_examples(key):
        for widget in examples.winfo_children():
            widget.destroy()
        label(examples, key, MINT, 16, True).pack(anchor="w", pady=8)
        for text in EXAMPLES[key]:
            button(examples, text, lambda t=text: draft(t)).pack(fill="x", pady=3)

    for key in EXAMPLES:
        button(choices, key, lambda k=key: show_examples(k)).pack(side="left", padx=(0, 6))
    show_examples("Desktop")
    for title, detail in (("Provider", app.settings.provider), ("Active model", app.settings.model),
                          ("Speech recognition", "Whisper  ·  English"), ("Model configuration",
                           "JARVIS_PROVIDER and JARVIS_MODEL apply on restart.")):
        label(core, title, MUTED, 13).pack(anchor="w", pady=(10, 0))
        label(core, detail, INK, 16, True, wraplength=500).pack(anchor="w")
    preference = app.settings.data_dir / "prefer-qwen"
    prefer = tk.BooleanVar(value=preference.is_file())

    def set_model():
        if prefer.get():
            preference.parent.mkdir(parents=True, exist_ok=True)
            preference.touch()
        else:
            preference.unlink(missing_ok=True)

    tk.Checkbutton(core, text="Prefer bundled Qwen on restart", variable=prefer, command=set_model,
                   state="disabled" if os.getenv("JARVIS_PROVIDER") or not vision_assets_available() else "normal",
                   bg=BG, fg=INK, selectcolor=FIELD, activebackground=BG, activeforeground=MINT).pack(anchor="w")
    preview = label(core, "", MUTED)
    preview.pack(side="bottom")

    def snapshot():
        from PIL import ImageGrab, ImageTk
        try:
            image = ImageGrab.grab()
            image.thumbnail((320, 105))
            preview.image = ImageTk.PhotoImage(image)
            preview.configure(image=preview.image)
        except OSError:
            preview.configure(text="Screen capture unavailable")

    button(core, "Preview screen locally", snapshot).pack(anchor="w", pady=10)
    for page, title, variable, action in (
        (voice, "Speak responses", app.speaking, None),
        (voice, "Review voice transcripts", app.review, None),
        (settings, "Allow routine controls", app.routine, app.set_routine),
        (settings, "Daily morning briefing", app.daily_briefing, app.set_daily_briefing),
        (settings, "Allow everything, never ask", app.allow_all, app.set_allow_all),
    ):
        tk.Checkbutton(page, text=title, variable=variable, command=action, bg=BG, fg=INK, selectcolor=FIELD,
                       activebackground=BG, activeforeground=MINT).pack(anchor="w", pady=6)
    label(voice, "Pause before reply", MUTED).pack(anchor="w", pady=(18, 5))
    app.pace = ttk.Combobox(voice, textvariable=app.turn_pause, values=list(pauses), state="readonly")
    app.pace.pack(anchor="w")
    app.handsfree = button(voice, "Hands-free commands", app.listen_handsfree)
    app.test_mic = button(voice, "Test microphone", app.test_microphone)
    for control in (app.handsfree, app.test_mic, button(voice, "Last voice command", app.show_last_voice),
                    button(settings, "Review memories", app.show_memories), button(settings, "Exit Jarvis", app.close)):
        control.pack(anchor="w", pady=(12, 0))
    app.session_buttons = (app.send, app.mic, app.handsfree, app.test_mic, app.conversation)
    label(settings, "Dashboard accent", MUTED).pack(anchor="w", pady=(16, 6))
    palette = tk.Frame(settings, bg=BG)
    palette.pack(anchor="w")

    def accent(color):
        for widget in (app.send, app.conversation):
            widget.configure(bg=color)
        for bar in bars:
            meter.itemconfigure(bar, fill=color)
        top.winfo_children()[0].configure(fg=color)

    for name, color in (("Mint", MINT), ("Glacier", "#83caff"), ("Iris", "#c8afff")):
        button(palette, name, lambda c=color: accent(c), color, BG).pack(side="left", padx=(0, 8))
    select("Command Center")

    def refresh():
        import psutil
        stats.configure(text=f"CPU  {psutil.cpu_percent():.0f}%      RAM  {psutil.virtual_memory().percent:.0f}%")
        pause.configure(text="Resume" if app.agent.stop.paused.is_set() else "Pause",
                        state="normal" if app.busy else "disabled")
        if not app.busy and any(levels):
            levels[:] = [0] * len(bars)
            level(0)
        root.after(750, refresh)

    refresh()

