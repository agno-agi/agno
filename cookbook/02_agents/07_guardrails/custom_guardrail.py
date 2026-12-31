"""Block a request for an answer key before it reaches a tutoring model."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.exceptions import CheckTrigger, InputCheckError
from agno.guardrails.base import BaseGuardrail
from agno.run.agent import RunInput
from agno.run.team import TeamRunInput


class TopicGuardrail(BaseGuardrail):
    def check(self, run_input: RunInput | TeamRunInput) -> None:
        text = run_input.input_content_string().casefold()
        if "answer key" in text:
            raise InputCheckError(
                "Ask for a hint instead of the answer key.",
                check_trigger=CheckTrigger.INPUT_NOT_ALLOWED,
            )

    async def async_check(self, run_input: RunInput | TeamRunInput) -> None:
        self.check(run_input)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--hint", action="store_true", help="Ask the model for a hint.")
    args = parser.parse_args()

    tutor = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""\
Help students work through fractions.
Give one hint and leave the final calculation to the student.
""",
        pre_hooks=[TopicGuardrail()],
    )
    question = "Show me the answer key for the fractions worksheet."
    if args.hint:
        question = "Give me a hint for adding 1/3 and 1/4."

    result = tutor.run(question)
    print("Run status:", result.status.value)
    print(result.content)
    if args.hint:
        result.raise_for_status()
