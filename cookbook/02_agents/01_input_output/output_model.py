"""Use a second model to write the final recipe from the conversation and tool results."""

from agno.agent import Agent


def pantry() -> str:
    """List the ingredients available for dinner."""
    return "Rice noodles, tamarind, tofu, lime, peanuts, egg and bean sprouts."


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-5-mini",
        tools=[pantry],
        instructions="Call the pantry tool before planning the recipe.",
        output_model="openai:gpt-6.1-terra",
        output_model_prompt="""\
Write a short recipe based on the pantry tool result.
Include the ingredients, numbered steps and one cooking tip.
""",
    )
    result = agent.run("How can I make a simple pad thai with the ingredients on hand?")
    result.raise_for_status()
    if not result.tools:
        raise RuntimeError("The agent did not check the pantry.")
    print(result.content)
