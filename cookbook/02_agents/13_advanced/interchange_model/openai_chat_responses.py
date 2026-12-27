"""Continue a Chat Completions conversation with OpenAI Responses."""

from agno.agent import Agent
from agno.models.message import Message


def get_weather(city: str) -> str:
    """Look up a second sample temperature."""
    return "London is 12 C." if city == "London" else "No sample for this city."


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        # A saved exchange in Chat Completions format, including the original tool result.
        additional_input=[
            Message(role="user", content="What is the temperature in Paris?"),
            Message(
                role="assistant",
                tool_calls=[
                    {
                        "id": "call_paris",
                        "type": "function",
                        "function": {
                            "name": "get_weather",
                            "arguments": '{"city":"Paris"}',
                        },
                    }
                ],
            ),
            Message(
                role="tool",
                tool_call_id="call_paris",
                tool_name="get_weather",
                content="Paris is 18 C.",
            ),
            Message(role="assistant", content="It is 18 C in Paris."),
        ],
        tools=[get_weather],
    )
    reply = agent.run(
        "Use get_weather for London and compare it with the earlier Paris reading. "
        "Which is warmer and by how much?"
    )
    reply.raise_for_status()
    print(reply.content)
