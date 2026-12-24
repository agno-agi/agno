"""Ask DeepSeek to solve a river crossing puzzle and draw each step."""

from agno.agent import Agent
from agno.models.deepseek import DeepSeek

if __name__ == "__main__":
    task = (
        "Three missionaries and three cannibals need to cross a river in a "
        "two-person boat. On either bank with missionaries present, the cannibals may "
        "never outnumber them. Show the safe crossings in an ASCII diagram."
    )

    agent = Agent(model=DeepSeek(id="deepseek-v4-pro"))

    agent.print_response(task, stream=True)
