"""Solve a river crossing puzzle with high reasoning effort on Sarvam."""

from agno.agent import Agent
from agno.models.sarvam import Sarvam

if __name__ == "__main__":
    agent = Agent(model=Sarvam(id="sarvam-105b", reasoning_effort="high"))
    prompt = (
        "Three missionaries and three cannibals need to cross a river. A boat "
        "carries one or two people. On either bank with missionaries, the cannibals "
        "must never outnumber them. Show a safe crossing as an ASCII diagram, one trip per row."
    )
    agent.print_response(prompt, stream=True, show_full_reasoning=True)
