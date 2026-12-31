"""Read a short news brief using Gemini's built-in Google Search."""

from agno.agent import Agent
from agno.models.google import Gemini

news_agent = Agent(
    name="News Agent",
    model=Gemini(id="gemini-3.7-flash", search=True),
    instructions="""\
Check the dates and link to primary sources.
Flag any story you could not verify.
""",
    add_datetime_to_context=True,
)

if __name__ == "__main__":
    news_agent.print_response(
        "What did NASA announce this month? Pick two highlights.", stream=True
    )
