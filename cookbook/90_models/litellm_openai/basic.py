"""Write a two-sentence mystery using a local LiteLLM proxy."""

from argparse import ArgumentParser

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stream", action="store_true", help="Print the answer as it arrives."
    )
    args = parser.parse_args()

    from agno.models.litellm import LiteLLMOpenAI

    agent = Agent(
        model=LiteLLMOpenAI(id="gpt-5.6-luna", base_url="http://127.0.0.1:4000")
    )
    question = "Write a two-sentence mystery set at a train station."
    agent.print_response(question, stream=args.stream)
