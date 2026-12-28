"""Stream the answer and read the final token and timing metrics."""

from agno.agent import Agent
from agno.run.agent import RunContentEvent, RunErrorEvent, RunOutput

if __name__ == "__main__":
    agent = Agent(model="openai:gpt-6.1-terra")
    for event in agent.run("Count from 1 to 10.", stream=True, yield_run_output=True):
        if isinstance(event, RunContentEvent) and event.content:
            print(event.content, end="", flush=True)
        elif isinstance(event, RunErrorEvent):
            raise RuntimeError(event.content or "The stream failed.")
        elif isinstance(event, RunOutput):
            event.raise_for_status()
            print()
            if event.metrics:
                print("Run tokens:", event.metrics.total_tokens)
                print("Seconds to first token:", event.metrics.time_to_first_token)
                print("Duration in seconds:", event.metrics.duration)
                for role, models in (event.metrics.details or {}).items():
                    for model in models:
                        print(role, model.id, model.total_tokens)
