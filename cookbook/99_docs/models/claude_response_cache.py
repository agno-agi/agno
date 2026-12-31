"""Compare two identical requests to Claude with a temporary response cache."""

from tempfile import TemporaryDirectory
from time import perf_counter

from agno.agent import Agent

if __name__ == "__main__":
    from agno.models.anthropic import Claude

    # A fresh folder keeps this run separate from earlier prompts and replies.
    with TemporaryDirectory() as directory:
        agent = Agent(
            model=Claude(
                id="claude-sonnet-4-6",
                cache_response=True,
                cache_dir=directory,
            )
        )
        question = "Write a two-sentence mystery about a cat detective."

        for attempt in (1, 2):
            start = perf_counter()
            reply = agent.run(question)
            reply.raise_for_status()
            elapsed = perf_counter() - start
            print(f"Request {attempt} took {elapsed:.3f} seconds")
            print(reply.content)
