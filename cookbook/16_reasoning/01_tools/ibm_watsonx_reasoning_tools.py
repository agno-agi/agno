"""Use reasoning tools with Llama on watsonx.ai to solve a river crossing."""

from agno.agent import Agent
from agno.tools.reasoning import ReasoningTools

instructions = """\
Use the reasoning tools to check the route.
Give a numbered list of crossings and a brief safety check.
"""

if __name__ == "__main__":
    from agno.models.ibm import WatsonX

    agent = Agent(
        model=WatsonX(id="meta-llama/llama-3-3-70b-instruct"),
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
