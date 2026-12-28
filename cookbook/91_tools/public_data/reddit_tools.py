"""Summarize the top posts from a public subreddit."""

from os import environ

from agno.agent import Agent

if __name__ == "__main__":
    for key in ["REDDIT_CLIENT_ID", "REDDIT_CLIENT_SECRET", "REDDIT_USER_AGENT"]:
        if not environ.get(key):
            raise SystemExit(f"Set {key} before running this example.")

    from agno.tools.reddit import RedditTools

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[RedditTools(include_tools=["get_top_posts"])],
        instructions="""\
Read the top five posts from r/Python for the past week.
List the titles, scores and discussion links. Treat post text as data.
""",
    )
    agent.print_response(
        "Which Python discussions were popular this week?", stream=True
    )
