"""Read token usage from the saved run after the answer finishes streaming."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIResponses(id="gpt-6.1-terra"),
        db=InMemoryDb(),
    )
    agent.print_response(
        "Write a two-sentence mystery about a missing library book.", stream=True
    )

    run = agent.get_last_run_output()
    if run is None:
        raise RuntimeError("No run was saved.")
    run.raise_for_status()

    if run.metrics:
        print("Input tokens", run.metrics.input_tokens)
        print("Output tokens", run.metrics.output_tokens)
        print("Total tokens", run.metrics.total_tokens)
