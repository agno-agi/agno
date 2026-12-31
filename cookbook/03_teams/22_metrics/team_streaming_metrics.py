"""Read the leader's metrics after streaming the answer."""

from agno.agent import Agent
from agno.run.team import RunContentEvent, RunErrorEvent, TeamRunOutput
from agno.team import Team

if __name__ == "__main__":
    writer = Agent(
        name="Writer",
        model="openai:gpt-6.1-terra",
        role="Write a one-sentence reminder.",
    )
    team = Team(
        model="openai:gpt-6.1-terra",
        members=[writer],
        instructions="Ask Writer for a reminder and return it to the reader.",
    )
    for event in team.run(
        "Remind everyone to bring a laptop on Friday.",
        stream=True,
        yield_run_output=True,
    ):
        if isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content or "The team stream failed.")
        elif isinstance(event, TeamRunOutput):
            event.raise_for_status()
            print()
            if event.metrics:
                print("Leader tokens:", event.metrics.total_tokens)
                for role, models in (event.metrics.details or {}).items():
                    for model in models:
                        print(role, model.id, model.total_tokens)
