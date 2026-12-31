"""Log the size of a request before checking it for personal details."""

import argparse

from agno.agent import Agent
from agno.guardrails import PIIDetectionGuardrail
from agno.run import RunStatus
from agno.run.agent import RunInput


def log_request(run_input: RunInput) -> None:
    # This hook runs before screening. Keep the question out of the log.
    print("Request length:", len(run_input.input_content_string()), "characters")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--clean",
        action="store_true",
        help="Omit the example email and call the model.",
    )
    args = parser.parse_args()

    agent = Agent(
        model="openai:gpt-6.1-terra",
        pre_hooks=[log_request, PIIDetectionGuardrail()],
        instructions="""\
Help a customer find a missing receipt.
Suggest two steps they can take without sharing personal details.""",
    )

    question = "Where can I find my receipt?"
    if not args.clean:
        question += " My email is pat@example.com."

    answer = agent.run(question)
    print("Run status:", answer.status.value)
    if answer.status == RunStatus.completed:
        print(answer.content)
    else:
        print("No reply. The guardrail blocked the request or the run failed.")
