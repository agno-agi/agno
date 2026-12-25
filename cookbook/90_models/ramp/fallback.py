"""Send Ramp Router an ordered fallback list and a per-provider timeout."""

from agno.agent import Agent
from agno.models.ramp import RampRouter
from agno.run.agent import RunContentEvent, RunErrorEvent

if __name__ == "__main__":
    # Supply catalog IDs in priority order. Router accepts only one of models or id.
    router = RampRouter(
        models=[
            "openai:gpt-5.6-luna",
            "anthropic:claude-haiku-4-5",
            "openai:gpt-5-nano:flex",
        ],
        provider_timeout=30,
        metadata={"team": "platform"},
    )
    agent = Agent(model=router)
    for event in agent.run("Write a haiku about routing.", stream=True):
        if isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content)
        if isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
    print()
