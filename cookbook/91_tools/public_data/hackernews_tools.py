"""Use the Hacker News toolkit to look for a new product in the top stories."""

from agno.agent import Agent
from agno.tools.hackernews import HackerNewsTools

agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=[HackerNewsTools(enable_get_user_details=False)],
    instructions="""\
Check the top five stories once. Look for a product launch.
Give its title and a link, or say that no launches appeared in the results.
""",
)

if __name__ == "__main__":
    agent.print_response("Which new products are on Hacker News?", stream=True)
