"""Use conversation history to revise a caption without attaching the photo again."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.media import Image

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra", db=InMemoryDb(), add_history_to_context=True
    )
    caption = agent.run(
        "Write a caption that names the bridge and describes its surroundings.",
        images=[
            Image(
                url="https://upload.wikimedia.org/wikipedia/commons/0/0c/GoldenGateBridge-001.jpg"
            )
        ],
    )
    caption.raise_for_status()
    print(caption.content)

    shorter = agent.run("Shorten that caption to eight words and keep the bridge name.")
    shorter.raise_for_status()
    print(shorter.content)
