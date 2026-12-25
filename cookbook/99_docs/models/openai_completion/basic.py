"""Ask for a two-sentence mystery through OpenAI Chat Completions."""

from agno.agent import Agent

if __name__ == "__main__":
    agent = Agent(model="openai-chat:gpt-5.4-mini")
    reply = agent.run("Write a two-sentence mystery about a locked library.")
    reply.raise_for_status()
    print(reply.content)
