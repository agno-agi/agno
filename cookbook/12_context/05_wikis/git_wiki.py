"""Publish an onboarding guide to a disposable Git wiki and read it back."""

import argparse
import asyncio
import os
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.context.wiki import GitBackend, WikiContextProvider
from agno.models.openai import OpenAIResponses


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Commit and push changes to the configured branch.",
    )
    args = parser.parse_args()
    repo_url = os.getenv("WIKI_REPO_URL")
    token = os.getenv("WIKI_GITHUB_TOKEN")
    if not args.publish or not repo_url or not token:
        print(
            "Set WIKI_REPO_URL and WIKI_GITHUB_TOKEN, then run with --publish to push to a demo repository."
        )
        return

    with TemporaryDirectory(dir=os.getenv("WIKI_LOCAL_PATH") or None) as directory:
        backend = GitBackend(
            repo_url=repo_url,
            github_token=token,
            branch=os.getenv("WIKI_BRANCH", "main"),
            local_path=directory,
        )
        wiki = WikiContextProvider(
            backend=backend, model=OpenAIResponses(id="gpt-6.1-terra")
        )
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=wiki.get_tools(),
            instructions=wiki.instructions(),
        )

        try:
            await wiki.asetup()
            await agent.aprint_response(
                "Use update_wiki to write notes/onboarding.md. On day one, clone "
                "the repository and run the tests. In week one, open a small PR.",
                stream=True,
            )
            await agent.aprint_response(
                "Use query_wiki to find my first day's tasks. Cite the file.",
                stream=True,
            )
        finally:
            await wiki.aclose()


if __name__ == "__main__":
    asyncio.run(main())
