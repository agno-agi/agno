"""Compare two decimals with separate reasoning and answer calls on Groq."""

if __name__ == "__main__":
    from agno.agent import Agent
    from agno.models.groq import Groq

    reasoning_agent = Agent(
        model=Groq(id="openai/gpt-oss-120b"),
        reasoning_model=Groq(
            id="openai/gpt-oss-120b",
            temperature=0.6,
            max_tokens=1024,
            top_p=0.95,
        ),
    )

    reasoning_agent.print_response(
        "Which is larger, 9.11 or 9.9? Show the comparison to two decimal places.",
        stream=True,
    )
