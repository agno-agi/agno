"""Search for two articles and compare what the sources say."""

import asyncio
from argparse import ArgumentParser

from agno.agent import Agent
from agno.models.groq import Groq
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--async", dest="use_async", action="store_true")
    args = parser.parse_args()

    # Newspaper creates its cache directories when imported.
    from agno.tools.newspaper4k import Newspaper4kTools

    agent = Agent(
        model=Groq(id="openai/gpt-oss-120b"),
        tools=[
            WebSearchTools(include_tools=["web_search"]),
            Newspaper4kTools(article_length=4000),
        ],
        instructions="""\
Search for two articles on the topic. Read each article before citing it.
Compare their claims in one paragraph and include the links.
Tell me if a source is unavailable.
""",
        tool_call_limit=4,
    )
    prompt = "What evidence do researchers cite for and against simulation theory?"
    if args.use_async:
        asyncio.run(agent.aprint_response(prompt, stream=True))
    else:
        agent.print_response(prompt, stream=True)
