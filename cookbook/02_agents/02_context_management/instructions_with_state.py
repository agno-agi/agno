"""Adjust the same workshop explanation for two different audiences."""

from agno.agent import Agent
from agno.run import RunContext


def get_run_instructions(run_context: RunContext) -> str:
    audience = (run_context.session_state or {}).get("audience", "general readers")
    return f"""Explain the topic to {audience}.
Use one example that the audience would recognize.
Keep the explanation under 60 words."""


agent = Agent(
    model="openai:gpt-6.1-terra",
    instructions=get_run_instructions,
)

if __name__ == "__main__":
    for audience in ("first-time programmers", "database engineers"):
        print(audience)
        agent.print_response(
            "What is a cache?",
            session_id=audience,
            session_state={"audience": audience},
        )
