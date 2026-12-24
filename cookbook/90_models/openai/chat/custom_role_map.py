"""Map developer instructions to a system message on a compatible Mistral endpoint."""

from os import getenv

from agno.agent import Agent
from agno.models.openai.like import OpenAILike

if __name__ == "__main__":
    key = getenv("MISTRAL_API_KEY")
    if not key:
        raise SystemExit("Set MISTRAL_API_KEY to use this example.")

    model = OpenAILike(
        id="mistral-medium-latest",
        base_url="https://api.mistral.ai/v1",
        api_key=key,
        role_map={"developer": "system"},
    )
    agent = Agent(
        model=model,
        system_message_role="developer",
        instructions="""\
Answer in one sentence.
Include the day and the meeting room.
""",
    )
    reply = agent.run(
        "Summarize this note. We moved the Friday review to the Oak room."
    )
    reply.raise_for_status()
    print(reply.content)
