"""Let a tool read the current user's profile from a run dependency."""

from agno.agent import Agent
from agno.run import RunContext


def get_user_profile(run_context: RunContext) -> dict:
    """Look up the experience level for the current user."""
    profiles = (run_context.dependencies or {}).get("profiles", {})
    return profiles.get(run_context.user_id, {"experience": "unknown"})


agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=[get_user_profile],
    instructions="""Use get_user_profile to look up the reader's experience.
Suggest one suitable Python exercise. Ask about experience if it is unknown.""",
)

if __name__ == "__main__":
    response = agent.run(
        "Which exercise should I try?",
        user_id="reader-1",
        dependencies={
            "profiles": {
                "reader-1": {"experience": "beginner"},
                "reader-2": {"experience": "advanced"},
            }
        },
        add_dependencies_to_context=False,
    )
    response.raise_for_status()
    print(response.content)
