"""Find a release, then optionally check whether Hacker News is discussing it."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.team import Team
from agno.tools.hackernews import HackerNewsTools
from agno.tools.websearch import WebSearchTools

researcher = Agent(
    name="Research Agent",
    model="openai:gpt-6.1-terra",
    tools=[WebSearchTools(enable_news=False)],
    instructions="""\
Search GitHub for the latest release of agno-agi/agno.
Report the tag, publication date and release URL. Say if you cannot verify them.
""",
)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--team", action="store_true", help="Also check Hacker News.")
    if parser.parse_args().team:
        analyst = Agent(
            name="HN Analyst",
            model="openai:gpt-6.1-terra",
            tools=[HackerNewsTools(enable_get_user_details=False)],
            instructions="""\
Fetch the ten top Hacker News stories. List their titles and URLs.
If the lookup fails, report the failure.
""",
        )
        team = Team(
            name="Research Team",
            model="openai:gpt-6.1-terra",
            members=[researcher, analyst],
            instructions="""\
Ask both members. Cite the release and any matching story.
Report how many stories were checked. Name any source you could not check.
""",
        )
        team.print_response(
            "Is the latest Agno release in the top ten on Hacker News?", stream=True
        )
    else:
        researcher.print_response("What is the latest Agno release?", stream=True)
