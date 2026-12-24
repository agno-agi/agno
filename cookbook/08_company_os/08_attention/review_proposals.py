"""See which tasks still need a decision after a duplicate is cancelled."""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.company import CompanyManager
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/company.db")) as db,
    ):
        company = CompanyManager(db)
        goal = company.create(name="Documentation")
        company.create_task(goal_id=goal["id"], title="Update the Python requirement")
        duplicate = company.create_task(
            goal_id=goal["id"], title="Correct the minimum Python version"
        )
        company.create_task(title="Order a test laptop")

        print("All proposals:", company.attention()["proposals"])
        print("Documentation proposals:", company.attention(goal["id"])["proposals"])

        company.transition_task(
            task_id=duplicate["id"],
            target="cancelled",
            reason="Already covered by the Python requirement update.",
        )
        print("Remaining proposals:", company.attention()["proposals"])
        tasks, _ = company.list_tasks(goal_id=goal["id"], status="backlog")
        for task in tasks:
            print("Documentation:", task["title"])
