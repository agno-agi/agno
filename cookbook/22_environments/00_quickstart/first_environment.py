"""Score eight independent attempts at each of two arithmetic tasks."""

from agno.agent import Agent
from agno.environments import Environment, Task, run_rollouts
from agno.scorer import CodeScorer
from pydantic import BaseModel


class Answer(BaseModel):
    value: int
    reasoning: str


def exact(run, expected):
    return run.content.value == expected


agent = Agent(model="openai:gpt-6.1-terra", output_schema=Answer)

env = Environment(
    name="mental-math",
    agent=agent,
    tasks=(
        Task(input="What is 17 x 23?", expected=391),
        Task(
            input=(
                "Compute 2718281828459045 multiplied by 1618033988749895. Add the "
                "decimal digits of the product, multiply that digit sum by 131071, "
                "then subtract the product's remainder modulo 65521."
            ),
            expected=20944939,
        ),
    ),
    # A named function, so the environment fingerprints cleanly: edit the function
    # and env_fingerprint flips, telling you the environment drifted.
    scorer=CodeScorer(exact),
)

if __name__ == "__main__":
    results = run_rollouts(env, k=8)
    print(results)

    summary = results.summary()
    print(f"Scored attempts: {summary['n_scored']} of {summary['n_attempts']}")
    print("Pass rate:", summary["pass_rate"])
    print("Environment fingerprint:", summary["env_fingerprint"])
    print("Policy fingerprint:", summary["policy_fingerprint"])
    print(
        "Mixed results:", [row.task.id for row in results.learning_zone().task_results]
    )
