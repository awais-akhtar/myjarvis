"""Compose the assistant runtime for interactive front ends."""
from ..agent.editing_commands import EDITING_ACTIONS
from ..agent.intents import ACTION_TOOLS
from ..agent.interpreter import Interpreter, look_at_screen
from ..agent.language_commands import LANGUAGE_ACTIONS
from ..agent.loop import Agent
from ..agent.stop import Stop
from ..agent.writing_commands import ACTIONS as WRITING_ACTIONS
from ..config import Settings, vision_assets_available
from ..models.gateway import Model
from ..storage.store import Store
from ..tools import child_process, highlight, pointer, pointing
from ..tools.control_session import ControlSession
from ..tools.extras import Extras
from ..tools.language_help import LanguageHelper
from ..tools.registry import build
from ..tools.skillpack import ACTIONS as SKILL_ACTIONS
from ..tools.skillpack import build_skills
from ..tools.steering import ACTIONS as STEERING_ACTIONS
from ..tools.steering import Steering
from ..tools.tab_control import ACTIONS as TAB_ACTIONS
from ..tools.tab_control import TabControl
from ..tools.text_editing import TextEditor
from ..tools.tool_finder import ToolFinder
from ..tools.writing import TYPING_TOOLS, Writer


def build_tools(settings: Settings, model: Model, stop=None, controls=None):
    """Create the tool registry, enabling local visual grounding for the Qwen provider."""
    local_vision = settings.provider == "qwen"
    locate = (lambda *args: model.vision_runtime().locate(*args)) if local_vision else None
    describe = None
    if local_vision or vision_assets_available():
        def describe(image, prompt):
            return model.vision_runtime().describe(image, prompt)
    return build(settings.workspace, settings.data_dir, stop, controls, local_vision, locate, describe)


def _spoken_examples() -> dict[str, str]:
    """An example sentence for each tool that has a spoken phrase, so the finder can say how to ask for it."""
    from ..agent.daily_commands import EXAMPLES
    return EXAMPLES


def create_agent(settings: Settings, approve) -> Agent:
    stop = Stop()
    model = Model(settings)
    model.cancel_event = stop.event
    controls = ControlSession()
    if settings.pointer:
        controls.pointer = pointer.glide
        controls.highlight = highlight.show_box
    tools = build_tools(settings, model, stop, controls)
    agent = Agent(model, tools, Store(settings.data_dir), stop, approve, settings.max_steps,
                  settings.planning)
    agent.controls = controls
    agent.takeover.enabled = settings.takeover
    agent.countdown.seconds = settings.countdown
    agent.solver_fallback = True
    agent.extras = Extras(settings, agent.store, tools["read_text"].function.__self__, tools)
    tools.update(agent.extras.tools())
    ACTION_TOOLS.update(Extras.ACTIONS)
    tools.update(build_skills(settings.data_dir, tools["set_timer"].function.__self__))
    ACTION_TOOLS.update(SKILL_ACTIONS)
    child_process.cancelled = stop.event.is_set  # saying stop ends a slow Windows program instead of waiting it out
    agent.finder = ToolFinder(lambda: tools, _spoken_examples)  # "what could do X" over every tool
    tools.update(agent.finder.tools())

    def compose(prompt, on_text=None):
        with model.streaming_to(on_text):
            return model.complete([{"role": "user", "content": prompt}], []).text

    writer = Writer(compose=compose, stream=compose, cancel_event=stop.event, pause_event=stop.paused)
    steering = Steering(settings.data_dir, label=pointing.label, edited=writer.forget)
    editor, tabs = TextEditor(forget=writer.forget), TabControl()
    language = LanguageHelper(lambda prompt: compose(prompt))
    for helper in (writer, steering, editor, tabs, language):  # one of each for the session: follow-ups need memory
        for name, tool in helper.tools().items():
            if name != "steer_scroll" and not tool.approval:  # typing and clicking ask until routine controls are on
                tool.approval = lambda _args: not controls.routine_enabled
            tools[name] = tool
    ACTION_TOOLS.update(WRITING_ACTIONS | STEERING_ACTIONS | EDITING_ACTIONS | TAB_ACTIONS | LANGUAGE_ACTIONS)
    agent.interpreter = Interpreter(look_at_screen)
    agent.interpreter.recall = agent.store.related
    agent.macros = tools["macro_run"].function.__self__  # replay goes back through the agent's own approvals
    agent.macros.agent = agent
    agent.recorder = agent.macros.recorder
    agent.undo_log = tools["undo"].function.__self__
    agent.undo_log.register(TYPING_TOOLS, writer.undo_step)  # what was typed can be erased again, exactly
    agent.undo_log.register(("steer_scroll",), steering.undo_step)
    agent.undo_log.register(("close_tabs",), tabs.undo_close)
    agent.undo_log.register(("window_pin",), tabs.undo_pin)
    if settings.escalation:
        agent.escalation = Model(settings.escalation)
        agent.escalation.cancel_event = stop.event
    return agent
