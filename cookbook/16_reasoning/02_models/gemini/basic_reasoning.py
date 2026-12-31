"""Compare a single Gemini call with a separate high-thinking pass."""

from agno.agent import Agent
from agno.models.google import Gemini

if __name__ == "__main__":
    question = (
        "Which decimal is larger, 9.11 or 9.9? Show the comparison using hundredths."
    )
    direct = Agent(model=Gemini(id="gemini-3.7-flash", thinking_level="low"))
    configured = Agent(
        model=Gemini(id="gemini-3.7-flash", thinking_level="low"),
        reasoning_model=Gemini(
            id="gemini-3.7-flash", thinking_level="high", include_thoughts=True
        ),
    )

    print("Single call with low thinking")
    direct.print_response(question, stream=True)

    print("High-thinking stage, then a low-thinking answer")
    response = configured.run(question)
    response.raise_for_status()
    print(response.content)
    print("Reasoning characters returned:", len(response.reasoning_content or ""))
