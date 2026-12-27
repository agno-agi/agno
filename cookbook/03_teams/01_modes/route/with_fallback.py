"""Give a generalist the requests that fall outside two specialties."""

from agno.agent import Agent
from agno.team import Team, TeamMode

sql = Agent(
    name="SQL expert",
    id="sql",
    model="openai:gpt-6.1-terra",
    role="Write a SQL query and explain the joins.",
)
python = Agent(
    name="Python expert",
    id="python",
    model="openai:gpt-6.1-terra",
    role="Show a short Python function and an example call.",
)
general = Agent(
    name="General assistant",
    id="general",
    model="openai:gpt-6.1-terra",
    role="Answer other questions with two practical tips.",
)

team = Team(
    mode=TeamMode.route,
    model="openai:gpt-6.1-terra",
    members=[sql, python, general],
    determine_input_for_members=False,
    instructions="""\
Choose the SQL expert for database queries and the Python expert for Python.
Route everything else to the General assistant.
""",
    show_members_responses=True,
)

if __name__ == "__main__":
    team.print_response(
        "In SQL, rank customers by total spend using customers(id, name) and "
        "orders(customer_id, total).",
        stream=True,
    )
    team.print_response("How can I give useful feedback in code review?", stream=True)
