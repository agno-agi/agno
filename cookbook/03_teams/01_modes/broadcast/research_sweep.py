"""Check a technical topic against two sources and an independent critique."""

import asyncio

from agno.agent import Agent
from agno.team import Team, TeamMode
from agno.tools.hackernews import HackerNewsTools
from agno.tools.websearch import WebSearchTools

web = Agent(
    name="Web researcher",
    id="web",
    model="openai:gpt-6.1-terra",
    role="Use web search to find a primary reference. Return its title and URL.",
    tools=[WebSearchTools(enable_news=False, fixed_max_results=3)],
)
news = Agent(
    name="News reader",
    id="news",
    model="openai:gpt-6.1-terra",
    role="Check the top five Hacker News stories for a match. Report when none match.",
    tools=[HackerNewsTools(enable_get_user_details=False)],
)
critic = Agent(
    name="Critic",
    id="critic",
    model="openai:gpt-6.1-terra",
    role="Describe what evidence would demonstrate adoption of this technology.",
)

team = Team(
    mode=TeamMode.broadcast,
    model="openai:gpt-6.1-terra",
    members=[web, news, critic],
    determine_input_for_members=False,
    instructions="""\
Send the same question to everyone. Separate facts, headlines and open questions.
Cite the source URLs. A small set of headlines cannot establish a trend.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    asyncio.run(
        team.aprint_response(
            "What evidence would support the claim that WebAssembly is used outside "
            "browsers?",
            stream=True,
        )
    )
