"""Compare one Claude call with an extra pass using extended thinking."""

from agno.agent import Agent
from agno.models.anthropic import Claude

if __name__ == "__main__":
    question = (
        "Which decimal is larger, 9.11 or 9.9? Show the comparison using hundredths."
    )
    direct = Agent(model=Claude(id="claude-sonnet-4-6"))
    configured = Agent(
        model=Claude(id="claude-sonnet-4-6"),
        reasoning_model=Claude(
            id="claude-sonnet-4-6", thinking={"type": "enabled", "budget_tokens": 1024}
        ),
    )

    print("Single Claude call")
    direct.print_response(question, stream=True)

    print("Separate Claude pass with extended thinking")
    response = configured.run(question)
    response.raise_for_status()
    print(response.content)
    print("Reasoning characters returned:", len(response.reasoning_content or ""))
