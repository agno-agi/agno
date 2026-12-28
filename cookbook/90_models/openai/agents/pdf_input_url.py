"""Choose a recipe by passing a public PDF URL to OpenAI."""

from agno.agent import Agent
from agno.media import File

if __name__ == "__main__":
    agent = Agent(model="openai:gpt-6.1-terra")
    reply = agent.run(
        "Choose a recipe from this PDF that uses coconut milk. Give its name and page number.",
        files=[
            File(url="https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf")
        ],
    )
    reply.raise_for_status()
    print(reply.content)
