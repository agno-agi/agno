"""Search the web through a local LiteLLM proxy and cite dated results."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.models.litellm import LiteLLMOpenAI
    from agno.tools.websearch import WebSearchTools

    agent = Agent(
        model=LiteLLMOpenAI(id="gpt-5.6-luna", base_url="http://127.0.0.1:4000"),
        tools=[WebSearchTools(include_tools=["web_search"])],
        add_datetime_to_context=True,
    )
    agent.print_response(
        "Search the web for two recent headlines from France. Include dates and sources.",
        stream=True,
    )
