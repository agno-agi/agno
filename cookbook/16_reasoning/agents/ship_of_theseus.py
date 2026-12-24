"""Compare two competing definitions of identity."""

from agno.agent import Agent
from agno.models.deepseek import DeepSeek

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        reasoning_model=DeepSeek(id="deepseek-v4-flash"),
    )
    agent.print_response(
        "Every plank of the Ship of Theseus has been replaced. Someone reconstructs a "
        "second ship with the original planks. Which ship is the original? Compare "
        "material identity and continuity of use.",
        stream=True,
    )
