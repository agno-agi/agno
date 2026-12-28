"""Use a customer's plan and earlier question to answer a follow-up."""

from contextlib import closing

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    with closing(SqliteDb(db_url="sqlite:///:memory:")) as db:
        agent = Agent(
            # Replay the saved question from SQLite on the next turn.
            model=OpenAIResponses(id="gpt-6.1-terra", store=False),
            db=db,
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
