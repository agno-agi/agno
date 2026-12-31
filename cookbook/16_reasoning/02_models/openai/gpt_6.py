"""Stream a GPT-6 Astra solution to the bridge puzzle."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIResponses(
            id="gpt-6-astra", reasoning_effort="medium", reasoning_summary="auto"
        ),
    )
    agent.print_response(
        "Four people take 1, 2, 5 and 10 minutes to cross a bridge. At most two may "
        "cross at once. Each crossing needs the only flashlight and takes as long as "
        "the slower traveler. Find the fastest schedule, including return trips, and "
        "explain why it is optimal.",
        stream=True,
        stream_events=True,
    )
