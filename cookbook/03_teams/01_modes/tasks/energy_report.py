"""Link three tasks with completed prerequisites and pass the results forward."""

from agno.agent import Agent
from agno.team import Team, TeamMode

collector = Agent(
    name="Data collector",
    id="collector",
    model="openai:gpt-6.1-terra",
    role="Extract each month's generation and demand from the supplied data.",
)
analyst = Agent(
    name="Analyst",
    id="analyst",
    model="openai:gpt-6.1-terra",
    role="Calculate the percentage of demand supplied by solar each month.",
)
writer = Agent(
    name="Report writer",
    id="writer",
    model="openai:gpt-6.1-terra",
    role="Explain the change in percentage points in one sentence.",
)

team = Team(
    mode=TeamMode.tasks,
    model="openai:gpt-6.1-terra",
    members=[collector, analyst, writer],
    max_iterations=6,
    instructions="""\
Create a task for Data collector and execute it first.
Only after it finishes, create and execute the Analyst task. Then do the same for Report writer.
For each follow-up put the completed task ID in the depends_on list.
Copy its result into the description.
Return the writer's sentence.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    team.print_response(
        "In April the school used 200 kWh and generated 50 kWh from solar. "
        "In May it used 180 kWh and generated 90 kWh. How did the solar share change?",
        stream=True,
    )
