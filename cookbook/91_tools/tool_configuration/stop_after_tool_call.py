"""Show web search results without asking the model to summarize them."""

from agno.agent import Agent
from agno.tools.websearch import WebSearchTools

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[
            WebSearchTools(enable_news=False, stop_after_tool_call_tools=["web_search"])
        ],
        tool_choice="required",
    )
    agent.print_response("Find two official guides to Python's asyncio library.")
