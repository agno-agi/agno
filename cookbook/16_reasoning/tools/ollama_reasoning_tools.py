"""Use reasoning tools with Ollama to check market data."""

from agno.agent import Agent
from agno.tools.reasoning import ReasoningTools
from agno.tools.websearch import WebSearchTools

instructions = """\
Use the tools to check each figure before drawing a conclusion.
Label the date and source of the data and flag missing values.
"""

if __name__ == "__main__":
    from agno.models.ollama.chat import Ollama

    agent = Agent(
        model=Ollama(host="http://localhost:11434", api_key=None, id="llama3.2:latest"),
        tools=[
            ReasoningTools(add_instructions=True, add_few_shot=True),
            WebSearchTools(),
        ],
        instructions=instructions,
    )
    agent.print_response(
        "Compare NVDA and TSLA using dated sources. Show the figures in a table and "
        "flag any missing data.",
        stream=True,
    )
