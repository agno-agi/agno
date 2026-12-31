"""Ask two reviewers how a field rename affects API clients."""

from agno.agent import Agent
from agno.team import Team, TeamMode

compatibility = Agent(
    name="Compatibility",
    role="Identify breaking changes to existing API clients.",
    instructions="List affected fields and explain the impact on existing clients.",
)

migration = Agent(
    name="Migration",
    role="Identify the changes required to migrate a client.",
    instructions="Provide migration steps for each affected field.",
)

review_team = Team(
    id="api-review",
    name="API Review",
    model="openai:gpt-6.1-terra",
    mode=TeamMode.broadcast,
    members=[compatibility, migration],
    instructions="Combine both reviews into a single migration guide.",
)

if __name__ == "__main__":
    result = review_team.run("GET /users renamed the name field to full_name.")
    result.raise_for_status()
    print(result.content)
