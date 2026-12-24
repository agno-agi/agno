"""Set a Gemini thinking budget for a river crossing puzzle."""

from agno.agent import Agent
from agno.models.google import Gemini

if __name__ == "__main__":
    task = (
        "Three missionaries and three cannibals need to cross a river in a "
        "two-person boat. On either bank with missionaries present, the cannibals may "
        "never outnumber them. Show the safe crossings in an ASCII diagram."
    )

    agent = Agent(
        model=Gemini(id="gemini-2.5-pro", thinking_budget=1280, include_thoughts=True)
    )

    agent.print_response(task, stream=True)
