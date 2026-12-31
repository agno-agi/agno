"""Use Ollama to check market data or compare Hacker News stories."""

from argparse import ArgumentParser

from agno.agent import Agent
from agno.tools import Toolkit
from agno.tools.hackernews import HackerNewsTools
from agno.tools.reasoning import ReasoningTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--news",
        action="store_true",
        help="Read Hacker News instead of searching the web.",
    )
    args = parser.parse_args()

    from agno.models.ollama.chat import Ollama

    if args.news:
        source: Toolkit = HackerNewsTools(enable_get_user_details=False)
        question = "Compare the top five Hacker News stories by topic. Include their titles and URLs."
    else:
        from agno.tools.websearch import WebSearchTools

        source = WebSearchTools()
        question = (
            "Compare NVDA and TSLA using dated sources. Show the figures in a table."
        )

    agent = Agent(
        model=Ollama(host="http://localhost:11434", api_key=None, id="llama3.2:latest"),
        tools=[ReasoningTools(add_instructions=True, add_few_shot=True), source],
        instructions="""\
Use think to plan the comparison and analyze to check it against the retrieved data.
Include sources and flag missing values.
""",
    )
    agent.print_response(question, stream=True)
