"""Find a safe river crossing and check each bank after every trip."""

from agno.agent import Agent
from agno.models.deepseek import DeepSeek

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        reasoning_model=DeepSeek(id="deepseek-v4-flash"),
    )
    agent.print_response(
        "Three missionaries and three cannibals must cross a river. The boat carries "
        "one or two people. Cannibals must never outnumber missionaries on a bank where "
        "missionaries are present. Show each crossing and the counts on both banks.",
        stream=True,
    )
