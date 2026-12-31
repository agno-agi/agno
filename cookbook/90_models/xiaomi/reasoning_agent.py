"""Solve a river crossing puzzle with MiMo thinking enabled."""

from agno.agent import Agent
from agno.models.xiaomi import MiMo

if __name__ == "__main__":
    agent = Agent(model=MiMo(id="mimo-v2.5-pro", use_thinking=True))
    prompt = (
        "Three missionaries and three cannibals need to cross a river. A boat "
        "carries one or two people. On either bank with missionaries, the cannibals "
        "must never outnumber them. Show a safe crossing as an ASCII diagram, one trip per row."
    )
    agent.print_response(prompt, stream=True, show_full_reasoning=True)
