"""Use reasoning tools with Azure OpenAI to check market data."""

from agno.agent import Agent
from agno.models.azure.openai_chat import AzureOpenAI
from agno.tools.reasoning import ReasoningTools
from agno.tools.websearch import WebSearchTools

instructions = """\
Use the tools to check each figure before drawing a conclusion.
Label the date and source of the data and flag missing values.
"""

if __name__ == "__main__":
    agent = Agent(
        model=AzureOpenAI(id="gpt-5.6-luna"),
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
