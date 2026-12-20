"""Compose the assistant runtime for interactive front ends."""
from ..agent.intents import ACTION_TOOLS
from ..agent.interpreter import Interpreter, look_at_screen
from ..agent.loop import Agent
from ..agent.stop import Stop
from ..agent.writing_commands import ACTIONS as WRITING_ACTIONS
from ..config import Settings, vision_assets_available
from ..models.gateway import Model
from ..storage.store import Store
from ..tools import pointer, pointing
from ..tools.control_session import ControlSession
from ..tools.extras import Extras
from ..tools.registry import build
from ..tools.skillpack import ACTIONS as SKILL_ACTIONS
from ..tools.skillpack import build_skills
from ..tools.steering import ACTIONS as STEERING_ACTIONS
from ..tools.steering import Steering
from ..tools.writing import Writer


def build_tools(settings: Settings, model: Model, stop=None, controls=None):
    """Create the tool registry, enabling local visual grounding for the Qwen provider."""
    local_vision = settings.provider == "qwen"
    locate = (lambda *args: model.vision_runtime().locate(*args)) if local_vision else None
    describe = None
    if local_vision or vision_assets_available():
        def describe(image, prompt):
            return model.vision_runtime().describe(image, prompt)
    return build(settings.workspace, settings.data_dir, stop, controls, local_vision, locate, describe)


def create_agent(settings: Settings, approve) -> Agent:
    stop = Stop()
    model = Model(settings)
    model.cancel_event = stop.event
    controls = ControlSession()
    if settings.pointer:
        controls.pointer = pointer.glide
    tools = build_tools(settings, model, stop, controls)
    agent = Agent(model, tools, Store(settings.data_dir), stop, approve, settings.max_steps,
                  settings.planning)
    agent.controls = controls
    agent.extras = Extras(settings, agent.store, tools["read_text"].function.__self__, tools)
    tools.update(agent.extras.tools())
    ACTION_TOOLS.update(Extras.ACTIONS)
    tools.update(build_skills(settings.data_dir, tools["set_timer"].function.__self__))
    ACTION_TOOLS.update(SKILL_ACTIONS)

    def compose(prompt, on_text=None):
        with model.streaming_to(on_text):
            return model.complete([{"role": "user", "content": prompt}], []).text

    writer = Writer(compose=compose, stream=compose, cancel_event=stop.event, pause_event=stop.paused)
    steering = Steering(settings.data_dir, label=pointing.label, edited=writer.forget)
    for helper in (writer, steering):  # one of each for the session: follow-ups need memory
        for name, tool in helper.tools().items():
            if name != "steer_scroll" and not tool.approval:  # typing and clicking ask until routine controls are on
                tool.approval = lambda _args: not controls.routine_enabled
            tools[name] = tool
    ACTION_TOOLS.update(WRITING_ACTIONS | STEERING_ACTIONS)
    agent.interpreter = Interpreter(look_at_screen)
    agent.macros = tools["macro_run"].function.__self__  # replay goes back through the agent's own approvals
    agent.macros.agent = agent
    agent.recorder = agent.macros.recorder
    agent.undo_log = tools["undo"].function.__self__
    if settings.escalation:
        agent.escalation = Model(settings.escalation)
        agent.escalation.cancel_event = stop.event
    return agent
