"""Provide an external result for a custom toolkit."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.tools import Toolkit


class OrderTools(Toolkit):
    def __init__(self) -> None:
        super().__init__(
            name="orders",
            tools=[self.delivery_status],
            external_execution_required_tools=["delivery_status"],
        )

    def delivery_status(self) -> str:
        """Check the status of the most recent order."""
        raise NotImplementedError("The application supplies the status.")


if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        tools=[OrderTools()],
    )
    run = agent.run(
        "Check my latest order with delivery_status. Where did it arrive and when?"
    )
    while run.is_paused:
        for request in run.active_requirements:
            if request.needs_external_execution:
                print("Looking up the delivery in the sample order history")
                request.set_external_execution_result(
                    "Package 317 reached York at 09:15."
                )
        run = agent.continue_run(
            run_id=run.run_id, session_id=run.session_id, requirements=run.requirements
        )
    run.raise_for_status()
    print(run.content)
