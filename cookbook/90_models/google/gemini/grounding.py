"""Ask Gemini to ground a market summary in current Google Search results."""

from agno.agent import Agent
from agno.models.google import Gemini

if __name__ == "__main__":
    agent = Agent(
        model=Gemini(id="gemini-3.7-flash", search=True),
        add_datetime_to_context=True,
        instructions="""\
Use Google Search to identify two recent changes in renewable energy markets.
Include the date and source of each change so the reader can check the evidence.
""",
    )

    agent.print_response(
        "What are the current market trends in renewable energy?", stream=True
    )
