"""Look up each reader’s preferred language before answering."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.run import RunContext

profiles = {"ana": "Spanish", "sam": "English"}


def get_user_profile(run_context: RunContext) -> str | None:
    language = profiles.get(run_context.user_id)
    if language:
        return f"The user's preferred language is {language}."
    return None


agent = Agent(
    model=OpenAIResponses(id="gpt-6.1-terra", store=False),
    instructions="Greet the user in their preferred language when available.",
    context=get_user_profile,
)

if __name__ == "__main__":
    agent.print_response("Say hello!", user_id="ana")
    agent.print_response("Say hello!", user_id="sam")
