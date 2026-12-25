"""Send the same prompt twice with a fresh, temporary response cache."""

from argparse import ArgumentParser
from tempfile import TemporaryDirectory
from time import perf_counter

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--stream", action="store_true", help="Stream both answers.")
    args = parser.parse_args()

    with TemporaryDirectory() as folder:
        agent = Agent(
            model=OpenAIResponses(
                id="gpt-6.1-terra",
                cache_response=True,
                cache_dir=folder,
                store=False,
            )
        )
        prompt = "Write a two-sentence mystery about a cat detective."

        for attempt in (1, 2):
            start = perf_counter()
            if args.stream:
                agent.print_response(prompt, stream=True)
            else:
                reply = agent.run(prompt)
                reply.raise_for_status()
                print(reply.content)
            elapsed = perf_counter() - start
            print(f"Request {attempt} took {elapsed:.3f} seconds")
