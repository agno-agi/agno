"""Grade three customer service replies together and inspect the batch pass rate."""

from agno.db.sqlite import SqliteDb
from agno.eval.agent_as_judge import AgentAsJudgeEval
from agno.models.openai import OpenAIResponses

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/evals/agent_as_judge_batch.db")

    evaluation = AgentAsJudgeEval(
        telemetry=False,
        model=OpenAIResponses(id="gpt-6.1-terra"),
        name="Customer Service Quality",
        criteria="Response should be empathetic, professional, and helpful",
        scoring_strategy="binary",
        db=db,
    )

    cases = [
        {
            "input": "My order is late.",
            "output": "I'm sorry about the delay. Can you share the order number so I can check?",
        },
        {"input": "Can I get a refund?", "output": "Read the policy yourself."},
        {
            "input": "The item arrived broken.",
            "output": "I'm sorry it arrived damaged. Would you prefer a refund or a replacement?",
        },
    ]
    result = evaluation.run(cases=cases)
    returned = len(result.results) if result else 0
    print(f"Grades returned: {returned}/{len(cases)}")
    if not result or returned != len(cases):
        raise RuntimeError(
            "Incomplete batch. Check the missing grades before comparing runs."
        )

    for grade in result.results:
        print("\nReply:", grade.output)
        print(
            "Meets the criteria:" if grade.passed else "Needs revision:", grade.reason
        )
    print(f"\nPass rate: {result.pass_rate:.1f}%")
    print("Evaluation ID:", result.run_id)
