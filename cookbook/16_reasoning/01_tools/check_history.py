"""Use planning tools to separate historical claims from interpretations."""

from agno.agent import Agent
from agno.tools.reasoning import ReasoningTools

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[ReasoningTools(add_instructions=True)],
        instructions="""\
Use think to identify two competing explanations for the treaty terms.
Use analyze to check each against the timeline.
Distinguish events from interpretations and flag claims that need sources.
""",
    )
    agent.print_response(
        "What shaped the Treaty of Versailles in 1919? How did the terms affect "
        "Germany, and why do historians disagree about their role in World War II?",
        stream=True,
    )
