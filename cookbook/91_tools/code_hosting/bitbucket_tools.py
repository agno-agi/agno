"""Find open pull requests in one Bitbucket repository."""

from os import environ

from agno.agent import Agent

if __name__ == "__main__":
    for key in [
        "BITBUCKET_USERNAME",
        "BITBUCKET_TOKEN",
        "BITBUCKET_WORKSPACE",
        "BITBUCKET_REPO_SLUG",
    ]:
        if not environ.get(key):
            raise SystemExit(f"Set {key} before running this example.")

    from agno.tools.bitbucket import BitbucketTools

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            BitbucketTools(
                workspace=environ["BITBUCKET_WORKSPACE"],
                repo_slug=environ["BITBUCKET_REPO_SLUG"],
                include_tools=["list_all_pull_requests"],
            )
        ],
        instructions="""\
List open pull requests. Show the number, title and link for each one.
If the response contains another page, mention that more results are available.
""",
    )
    agent.print_response("Which pull requests are waiting for review?", stream=True)
