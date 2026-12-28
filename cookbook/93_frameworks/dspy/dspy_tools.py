"""Choose a cycling destination using a DSPy ReAct program and sample forecasts."""

from agno.agents.dspy import DSPyAgent


def forecast(city: str) -> str:
    """Look up a sample forecast for London or Tokyo."""
    forecasts = {"london": "14 C, rain", "tokyo": "22 C, sunny"}
    return forecasts.get(city.strip().lower(), "No sample forecast for that city.")


if __name__ == "__main__":
    import dspy

    agent = DSPyAgent(
        name="Cycling guide",
        program=dspy.ReAct("question -> answer", tools=[forecast], max_iters=4),
        lm=dspy.LM("openai/gpt-6.1-terra"),
    )
    agent.print_response(
        "Check both sample forecasts. Would you cycle in Tokyo or London to avoid rain?",
        stream=False,
    )
