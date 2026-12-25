"""Use a customer's plan and earlier question to answer a follow-up."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            db=SqliteDb(db_file=str(Path(directory) / "support.db")),
            instructions="""The customer is on the {plan} plan.
All plans include email support. The enterprise plan also includes phone support.
Answer in one sentence using only these policies.""",
            session_state={"plan": "enterprise"},
            add_history_to_context=True,
            num_history_runs=3,
        )

        for question in ("Can I call support?", "What other option do I have?"):
            print(question)
            agent.print_response(
                question, user_id="customer-42", session_id="support-thread-7"
            )
