"""
User Profile
============

Look up the current user's preferences before answering. Try changing the user
ID to one that has no profile.
"""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.run import RunContext

# ---------------------------------------------------------------------------
# Look up the profile
# ---------------------------------------------------------------------------
profiles = {"ana": "Spanish", "sam": "English"}


def get_user_profile(run_context: RunContext) -> str | None:
    language = profiles.get(run_context.user_id)
    if language:
        return f"The user's preferred language is {language}."
    return None


# ---------------------------------------------------------------------------
# Create the Agent
# ---------------------------------------------------------------------------
agent = Agent(
    model=OpenAIResponses(id="gpt-5.6-luna", store=False),
    instructions="Greet the user in their preferred language when available.",
    context=get_user_profile,
)

# ---------------------------------------------------------------------------
# Run the Agent
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    agent.print_response("Say hello!", user_id="ana")
    agent.print_response("Say hello!", user_id="sam")
