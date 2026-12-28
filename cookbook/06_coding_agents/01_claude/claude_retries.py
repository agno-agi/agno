"""Review a shipping rule with up to two retries for transient Claude failures.

A successful first attempt needs no retry. Print retry notices as they arrive
and use only the final answer, since a failed attempt can emit partial text.
"""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agents.base import ExternalRunWarningEvent
from agno.agents.claude import ClaudeAgent
from agno.db.sqlite import SqliteDb
from agno.run.agent import RunOutput
from agno.run.base import RunStatus

prompt = """\
Orders of $100 or more qualify for free shipping. Review this Python function.
What happens for an order of exactly $100? Suggest a one-line fix.
Do not use tools.

def ships_free(total):
    return total > 100
"""


if __name__ == "__main__":
    with TemporaryDirectory() as workspace:
        agent = ClaudeAgent(
            id="shipping-review",
            model="claude-sonnet-5-5",
            tools=[],
            setting_sources=[],
            strict_mcp_config=True,
            max_turns=4,
            max_budget_usd=0.5,
            cwd=workspace,
            db=SqliteDb(db_file=str(Path(workspace) / "runs.db")),
            retries=2,
            delay_between_retries=1,
            exponential_backoff=True,
        )

        # Agno resumes the Claude session if the SDK started one before the failure.
        for event in agent.run(
            prompt, session_id="shipping", stream=True, yield_run_output=True
        ):
            if isinstance(event, ExternalRunWarningEvent):
                warning = event.warning or {}
                if warning.get("type") == "retry":
                    print(
                        f"Attempt {warning['attempt']} of {warning['attempts']} failed. "
                        f"Retrying in {warning['delay']}s."
                    )
            elif isinstance(event, RunOutput):
                attempts = (event.metadata or {}).get("attempts", 1)
                print(
                    f"Run {event.run_id} ended with {event.status.value}. Attempts: {attempts}"
                )
                if event.status != RunStatus.completed:
                    raise SystemExit("Review stopped without a final answer.")
                print(event.content)
