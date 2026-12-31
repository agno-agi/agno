"""Ask billing and technical specialists to investigate the same support ticket."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.team import Team

if __name__ == "__main__":
    model = "openai:gpt-6.1-terra"
    billing = Agent(
        id="billing",
        name="Billing",
        role="Explain how to distinguish a pending authorization from a settled charge.",
        model=model,
    )
    technical = Agent(
        id="technical",
        name="Technical",
        role="Identify the checkout error and suggest a safe diagnostic check.",
        model=model,
    )
    with TemporaryDirectory() as folder:
        team = Team(
            name="Support",
            model=model,
            members=[billing, technical],
            db=SqliteDb(db_file=str(Path(folder) / "support.db")),
            add_history_to_context=True,
            num_history_runs=5,
            instructions="""\
Consult both specialists when checkout and billing overlap.
Never request card details or claim to have changed a charge.
Escalate unresolved payment issues for human review.
""",
        )
        for message in (
            "Checkout returned HTTP 500. I see two charges.",
            "One is pending and one has settled. What should I do next?",
        ):
            result = team.run(message, user_id="customer-42", session_id="ticket-1842")
            result.raise_for_status()
            print(message)
            print(result.content)
