"""Ask a local model to call a news search tool that reaches external websites."""

from agno.agent import Agent
from agno.models.llmman import Llmman
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    agent = Agent(
        model=Llmman(id="qwen3:0.6b-q4_K_M"),
        tools=[WebSearchTools(enable_search=False, fixed_max_results=3)],
        instructions="""\
Use search_news to find recent reports.
Summarize one story and include its source URL.
If the search returns no articles, say so.
""",
        tool_call_limit=1,
    )
    result = agent.run("What's in the news about rail travel in France?")
    result.raise_for_status()
    if not any(call.tool_name == "search_news" for call in result.tools or []):
        raise RuntimeError(
            "The model skipped search_news. Try a model that supports tool calls."
        )
    print(result.content)
