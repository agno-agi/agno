"""Send a question and a public image together in one request."""

from agno.agent import Agent
from agno.media import Image

agent = Agent(model="openai:gpt-6.1-terra")

if __name__ == "__main__":
    photo = Image(url="https://agno-public.s3.amazonaws.com/images/krakow_mariacki.jpg")
    agent.print_response(
        "Describe the buildings in this photo in two sentences.",
        images=[photo],
        stream=True,
    )
