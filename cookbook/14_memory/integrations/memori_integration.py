"""Register the agent's OpenAI client with Memori to recall developer preferences."""

from os import getenv
from pathlib import Path

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    from memori import Memori
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    path = Path(getenv("DATABASE_PATH", "tmp/memori_agno.db"))
    path.parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(f"sqlite:///{path}")
    session = sessionmaker(bind=engine)

    # Register the same cached client that the agent will use.
    model = OpenAIResponses(id="gpt-6.1-terra")
    memory = Memori(conn=session).llm.register(model.get_client())
    memory.attribution(entity_id="cookbook-developer", process_id="demo-session")
    memory.config.storage.build()

    agent = Agent(
        model=model,
        instructions="Use saved programming and scheduling preferences when relevant.",
    )
    for message in (
        "I build web applications with Python.",
        "What do you remember about my programming background?",
        "I prefer focused work from 8 to 11 in the morning.",
        "When do you suggest scheduling my next coding session?",
    ):
        print(message)
        agent.print_response(message, stream=True)
