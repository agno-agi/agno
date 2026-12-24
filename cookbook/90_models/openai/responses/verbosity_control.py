"""Compare short and detailed answers to the same prompt using OpenAI Responses."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    brief = Agent(model=OpenAIResponses(id="gpt-6.1-terra", verbosity="low"))
    detailed = Agent(model=OpenAIResponses(id="gpt-6.1-terra", verbosity="high"))
    question = "How does a library decide where to put a new book on its shelves?"

    for label, agent in (("Low verbosity", brief), ("High verbosity", detailed)):
        print(label)
        run = agent.run(question)
        run.raise_for_status()
        print(run.content)
