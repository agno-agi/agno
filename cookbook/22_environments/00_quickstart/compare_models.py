"""Compare two models on the same support tickets and save the first run."""

from pathlib import Path

from agno.agent import Agent
from agno.environments import Environment, EnvironmentRunResult, Task, run_rollouts
from agno.models.openai import OpenAIResponses
from agno.scorer import CodeScorer
from pydantic import BaseModel


class Triage(BaseModel):
    category: str  # one of: billing, bug, feature_request, account_access
    reasoning: str


def label_matches(run, expected):
    return run.content.category.strip().lower() == expected


_TASKS_PATH = Path(__file__).parent / "data" / "support_triage.jsonl"
_OUTPUT_DIR = Path(__file__).parent / "data" / "generated"

agent = Agent(
    model="openai:gpt-6.1-terra",
    output_schema=Triage,
    instructions="""\
Triage the customer message into exactly one category: billing, bug,
feature_request, or account_access.
""",
)

env = Environment(
    name="support-triage",
    agent=agent,
    tasks=Task.from_jsonl(_TASKS_PATH),
    scorer=CodeScorer(label_matches),
)

if __name__ == "__main__":
    _OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    baseline_path = _OUTPUT_DIR / "triage_baseline.json"

    # Baseline: the model the agent ships with today.
    baseline = run_rollouts(env, k=8)
    print(baseline)
    baseline.save(baseline_path)
    print(f"baseline saved to {baseline_path}")
    print()

    # Keep the tasks fixed and change the model for this run only.
    candidate = run_rollouts(env, k=8, model=OpenAIResponses(id="gpt-5-mini"))
    print(candidate)
    print()

    # Reload the baseline as a second session would, then diff.
    baseline = EnvironmentRunResult.load(baseline_path)
    diff = candidate.diff(baseline)
    print(diff)

    # The decision, in two numbers.
    baseline_rate = baseline.summary()["pass_rate"]
    candidate_rate = candidate.summary()["pass_rate"]
    print()
    print(f"baseline pass rate:  {baseline_rate}")
    print(f"candidate pass rate: {candidate_rate}")
