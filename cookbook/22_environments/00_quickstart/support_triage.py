"""Classify support tickets and export passing answers from ambiguous tasks."""

from pathlib import Path

from agno.agent import Agent
from agno.environments import Environment, Task, run_rollouts, to_sft_jsonl
from agno.scorer import CodeScorer
from pydantic import BaseModel


BUCKETS = ("billing", "bug", "feature_request", "account_access")


class Triage(BaseModel):
    category: str
    reason: str


agent = Agent(
    model="openai:gpt-6.1-terra",
    output_schema=Triage,
    instructions=f"""\
Classify each support ticket into exactly one of these categories.
{", ".join(BUCKETS)}
Pick the single best fit.
""",
)


env = Environment(
    name="support-ticket-triage",
    agent=agent,
    tasks=(
        Task(
            id="double-charge",
            input="I was charged twice for my July invoice. Refund one.",
            expected="billing",
        ),
        Task(
            id="export-bug",
            input="The export button does nothing; the console shows a TypeError.",
            expected="bug",
        ),
        Task(
            id="dark-mode",
            input="Please add a dark mode -- half my team works nights.",
            expected="feature_request",
        ),
        Task(
            id="locked-out",
            input="Can't log in since this morning and the reset email never arrives.",
            expected="account_access",
        ),
        Task(
            id="crash-charge",
            input="The app crashed mid-payment and now I see two pending charges.",
            expected="billing",
        ),
        Task(
            id="slow-then-refund",
            input="Reports take 30s to load and I want a refund for the trouble.",
            expected="billing",
        ),
    ),
    scorer=CodeScorer(lambda run, expected: run.content.category == expected),
)

if __name__ == "__main__":
    results = run_rollouts(env, k=8, concurrency=4)
    print(results)

    zone = results.learning_zone()
    print("\nTasks with mixed results:")
    for task_result in zone.task_results:
        print(f"  - {task_result.task.id}: {task_result.pass_rate:.2f}")

    if zone.task_results:
        output = (
            Path(__file__).resolve().parent / "data" / "generated" / "triage_sft.jsonl"
        )
        report = to_sft_jsonl(zone, output)
        print(f"Exported {report.n_written} passing conversations to {output}")
    else:
        print("No task had both a pass and a failure. Existing files are unchanged.")
