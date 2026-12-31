"""Send the same request twice and inspect the local response cache."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        model = OpenAIResponses(
            id="gpt-6.1-terra", cache_response=True, cache_dir=directory
        )
        agent = Agent(model=model)
        question = "Write a two-sentence mystery about a cat who solves problems."

        for attempt in (1, 2):
            start = perf_counter()
            response = agent.run(question)
            response.raise_for_status()
            elapsed = perf_counter() - start
            entries = len(list(Path(directory).glob("*.json")))
            print(f"Run {attempt} took {elapsed:.3f}s. Cache entries: {entries}")
            print(response.content)
