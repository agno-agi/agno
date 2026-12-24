"""Switch between OpenAI Responses and Claude without losing earlier tool results."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb


def get_weather(city: str) -> str:
    """Look up the sample temperature for one city."""
    temperatures = {"Paris": 18, "London": 12, "Tokyo": 25}
    if city not in temperatures:
        return "No sample for this city."
    return f"{city} is {temperatures[city]} C."


if __name__ == "__main__":
    from agno.models.anthropic import Claude
    from agno.models.openai import OpenAIResponses

    responses = OpenAIResponses(id="gpt-6.1-terra", store=False)
    claude = Claude()

    agent = Agent(
        model=responses,
        db=InMemoryDb(),
        session_id="city-forecasts",
        add_history_to_context=True,
        tools=[get_weather],
        instructions="""\
Look up each new city using get_weather with just the city name.
For comparisons, use the temperatures already in the conversation.
""",
    )

    for model, question in (
        (responses, "What is the temperature in Paris?"),
        (claude, "What is the temperature in London?"),
        (responses, "What is the temperature in Tokyo?"),
        (claude, "Rank the cities from warmest to coolest with their temperatures."),
    ):
        agent.model = model
        print(model.name, question)
        reply = agent.run(question)
        reply.raise_for_status()
        print(reply.content)
