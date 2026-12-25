"""Repeat a Chat Completions prompt using a temporary response cache."""

from tempfile import TemporaryDirectory
from time import perf_counter

from agno.agent import Agent
from agno.models.utils import get_model

if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        model = get_model("openai-chat:gpt-5.4-mini")
        if model is None:
            raise RuntimeError("Choose a model to cache.")
        model.cache_response = True
        model.cache_dir = folder
        agent = Agent(model=model)
        prompt = "Write a two-sentence mystery about a cat detective."
        for attempt in (1, 2):
            start = perf_counter()
            reply = agent.run(prompt)
            reply.raise_for_status()
            elapsed = perf_counter() - start
            print(f"Run {attempt} took {elapsed:.3f} seconds")
            print(reply.content)
