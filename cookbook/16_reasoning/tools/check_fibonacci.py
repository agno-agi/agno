"""Use explicit planning tools to check a Fibonacci function with GPT-4.1."""

from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.reasoning import ReasoningTools

if __name__ == "__main__":
    agent = Agent(
        model=OpenAIResponses(id="gpt-4.1"),
        tools=[ReasoningTools(add_instructions=True)],
    )
    agent.print_response(
        "Use think to plan a function that returns the first n Fibonacci numbers "
        "starting with 0. Use analyze to check n = 0, 1 and 7. "
        "Show the function and the expected output for each case.",
        stream=True,
    )
