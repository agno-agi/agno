"""Use reasoning tools with OpenAI to solve a river crossing."""

from agno.agent import Agent
from agno.tools.reasoning import ReasoningTools

instructions = """\
Use think to plan the route and analyze to check the safety of each bank.
Give a numbered list of crossings and a brief safety check.
"""

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[ReasoningTools(add_instructions=True)],
        instructions=instructions,
    )
    agent.print_response(
        "A farmer has to ferry a fox, a chicken and a bag of grain across a river. The "
        "boat holds the farmer and one item. Left alone together, the fox eats the "
        "chicken or the chicken eats the grain. List each crossing, including returns, "
        "and check who stays behind.",
        stream=True,
    )
