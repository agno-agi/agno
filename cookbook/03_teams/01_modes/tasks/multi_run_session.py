"""Refer to a previous task result in a second run of the same session."""

from agno.agent import Agent
from agno.db.in_memory import InMemoryDb
from agno.team import Team, TeamMode
from agno.team.task import load_task_list

researcher = Agent(
    name="Researcher",
    id="researcher",
    model="openai:gpt-6.1-terra",
    role="List one advantage of each architecture for the supplied project.",
)
analyst = Agent(
    name="Analyst",
    id="analyst",
    model="openai:gpt-6.1-terra",
    role="Make a recommendation using the constraints in the earlier comparison.",
)

team = Team(
    mode=TeamMode.tasks,
    model="openai:gpt-6.1-terra",
    members=[researcher, analyst],
    max_iterations=6,
    db=InMemoryDb(),
    add_history_to_context=True,
    num_history_runs=1,
    instructions="""\
For the initial comparison, create and execute a task for Researcher.
For the follow-up, include the previous constraints and comparison in a new task for Analyst.
Execute that task and return the recommendation.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    comparison = team.run(
        "Project Cedar has five developers and one deployment per week. "
        "Compare a monolith and microservices.",
        session_id="architecture",
    )
    print(comparison.content)
    recommendation = team.run(
        "Which approach suits us? Mention the project name and team size.",
        session_id="architecture",
    )
    print(recommendation.content)
    print("Tasks in this session")
    for task in load_task_list(recommendation.session_state).tasks:
        print(f"{task.title} [{task.status.value}]")
