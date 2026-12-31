"""Compare tasks with varying scores to tasks with both a pass and a failure."""

from agno.agent import Agent
from agno.environments import Environment, Task, run_rollouts
from agno.models.openai import OpenAIResponses
from agno.scorer import JudgeScorer

agent = Agent(
    model=OpenAIResponses(id="gpt-6.1-terra", reasoning_effort="low"),
    instructions="""\
Rewrite each support draft in no more than 80 words. Open by naming the customer's
concrete impact, apologize once, preserve all stated facts, and close with a
company-owned next step and follow-up window. Do not claim an unresolved issue is
fixed.
""",
)

rubric = (
    "Score the reply from 1 to 10. Award two points each for: a specific impact "
    "acknowledgment in the opening sentence; exactly one direct apology; exact "
    "preservation of every fact; a final company-owned action with a concrete "
    "follow-up window; and no invented cause, status, approval, or resolution. "
    "A material factual change caps the raw score at 4."
)

environment = Environment(
    name="numeric-support-judge",
    agent=agent,
    tasks=(
        Task(
            id="refund-delay",
            input=(
                "Draft: We received the $42.50 refund request for order A-1001 "
                "on 2026-07-14. Finance is still reviewing it."
            ),
        ),
        Task(
            id="lost-edits",
            input=(
                "Draft: The 2026-07-14 outage erased two days of edits. We "
                "restored the 2026-07-12 backup and applied a 20% credit. "
                "Engineering has not identified the cause."
            ),
        ),
    ),
    scorer=JudgeScorer(
        model=OpenAIResponses(id="gpt-6.1-terra", reasoning_effort="low"),
        criteria=rubric,
        mode="numeric",
        threshold=9,
    ),
)


if __name__ == "__main__":
    results = run_rollouts(environment, k=4)
    print(results)
    print()

    varying_scores = []
    for row in results.task_results:
        values = [a.score.value for a in row.attempts if a.score is not None]
        if len(set(values)) > 1:
            varying_scores.append(row.task.id)
        print(f"{row.task.id}: normalized scores={values}, pass rate={row.pass_rate}")

    mixed_results = [row.task.id for row in results.learning_zone().task_results]
    print("Varying scores:", varying_scores)
    print("Mixed pass and fail:", mixed_results)
