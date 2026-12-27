"""Collect three completed prerequisites for a launch plan."""

from agno.agent import Agent
from agno.team import Team, TeamMode
from agno.team.task import load_task_list

researcher = Agent(
    name="Market researcher",
    id="researcher",
    model="openai:gpt-6.1-terra",
    role="Extract the audience and problem from the customer interviews.",
)
strategist = Agent(
    name="Strategist",
    id="strategist",
    model="openai:gpt-6.1-terra",
    role="Turn the evidence into one positioning statement.",
)
writer = Agent(
    name="Copywriter",
    id="writer",
    model="openai:gpt-6.1-terra",
    role="Write a launch headline that reflects the positioning.",
)
coordinator = Agent(
    name="Launch coordinator",
    id="coordinator",
    model="openai:gpt-6.1-terra",
    role="Combine the audience, positioning and headline into a two-week launch plan.",
)

team = Team(
    mode=TeamMode.tasks,
    model="openai:gpt-6.1-terra",
    members=[researcher, strategist, writer, coordinator],
    max_iterations=10,
    instructions="""\
Execute a market research task, then use its result for strategy, then use that result for copy.
Create each new task only after the previous one finishes. Use its completed ID in depends_on.
Finally give Launch coordinator all three results and put all three completed IDs in depends_on.
Execute the launch task and return the two-week plan.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    response = team.run(
        "Five of eight engineering leads said pull requests wait a day for review. "
        "Our assistant summarizes a change for the reviewer. Plan a small launch."
    )
    for task in load_task_list(response.session_state).tasks:
        print(f"{task.id} {task.title} [{task.status.value}]")
        if task.dependencies:
            print("  Depends on", ", ".join(task.dependencies))
    print(response.content)
