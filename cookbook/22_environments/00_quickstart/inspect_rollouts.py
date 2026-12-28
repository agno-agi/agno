"""Find a task with mixed results in four saved attempts. No model or key required."""

from pathlib import Path

from agno.environments import EnvironmentRunResult

if __name__ == "__main__":
    sample = Path(__file__).resolve().parents[1] / "data" / "sample_rollouts.json"
    results = EnvironmentRunResult.load(sample)
    print(results)

    print("Scored attempts:", results.n_scored)
    print("Pass rate:", results.pass_rate)
    print("Tasks with both a pass and a failure:")
    for row in results.learning_zone().task_results:
        print(f"  {row.task.id}: {row.n_passed} of {row.n_scored} passed")
