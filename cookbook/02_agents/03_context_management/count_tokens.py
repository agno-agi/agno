"""See how much a tool definition and an output schema add to a prompt."""

from argparse import ArgumentParser

from agno.models.message import Message
from agno.utils.tokens import count_tokens
from pydantic import BaseModel


class Answer(BaseModel):
    answer: str


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--provider",
        action="store_true",
        help="Also send the prompt and tool definition to OpenAI for counting.",
    )
    args = parser.parse_args()
    model_id = "gpt-6.1-terra"
    messages = [
        Message(role="system", content="Keep the answer short."),
        Message(role="user", content="When does the library open on Saturdays?"),
    ]
    tools = [
        {
            "type": "function",
            "function": {
                "name": "library_hours",
                "description": "Look up opening hours for a day of the week.",
                "parameters": {
                    "type": "object",
                    "properties": {"day": {"type": "string"}},
                    "required": ["day"],
                },
            },
        }
    ]

    print("Messages", count_tokens(messages, model_id=model_id))
    total = count_tokens(messages, tools=tools, output_schema=Answer, model_id=model_id)
    print("With tool and schema", total)

    if args.provider:
        from agno.models.openai import OpenAIResponses

        model = OpenAIResponses(id=model_id)
        print(
            "Model count",
            model.count_tokens(messages, tools=tools, output_schema=Answer),
        )
