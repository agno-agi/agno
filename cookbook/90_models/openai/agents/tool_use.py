"""Find a museum's opening hours with a web search tool."""

from agno.agent import Agent
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[WebSearchTools(enable_news=False)],
        instructions="""\
Use web search to find the museum's official visitor page.
Give the opening hours and the source URL. Say if you cannot verify the hours.
""",
    )
    reply = agent.run("When can I visit the Louvre on Fridays?")
    reply.raise_for_status()
    print(reply.content)
