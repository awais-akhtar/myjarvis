"""Compose the assistant runtime for interactive front ends."""
from ..agent.loop import Agent
from ..agent.stop import Stop
from ..config import Settings, vision_assets_available
from ..models.gateway import Model
from ..storage.store import Store
from ..tools import pointer
from ..tools.control_session import ControlSession
from ..tools.registry import build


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
    agent.macros = tools["macro_run"].function.__self__  # replay goes back through the agent's own approvals
    agent.macros.agent = agent
    agent.recorder = agent.macros.recorder
    agent.undo_log = tools["undo"].function.__self__
    if settings.escalation:
        agent.escalation = Model(settings.escalation)
        agent.escalation.cancel_event = stop.event
    return agent
