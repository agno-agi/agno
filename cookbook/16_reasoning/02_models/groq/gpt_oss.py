"""Ask GPT-OSS on Groq to compare two decimals at medium reasoning effort."""

from agno.agent import Agent

if __name__ == "__main__":
    from agno.models.groq import Groq

    agent = Agent(
        model=Groq(
            id="openai/gpt-oss-120b",
            request_params={"reasoning_effort": "medium", "include_reasoning": True},
        )
    )
    agent.print_response(
        "Which is larger, 9.11 or 9.9? Show the comparison using hundredths.",
        stream=True,
    )
