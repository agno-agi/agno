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
            "input": "My order is delayed and I'm very upset!",
            "output": "I sincerely apologize for the delay. I understand how frustrating this must be. Let me check your order status right away and see how we can make this right for you.",
        },
        {
            "input": "Can you help me with a refund?",
            "output": "Of course! I'd be happy to help with your refund. Could you please provide your order number so I can process this quickly for you?",
        },
        {
            "input": "Your product is terrible!",
            "output": "I'm sorry to hear you're disappointed. Your feedback is valuable to us. Could you share more details about what went wrong so we can improve?",
        },
    ]
    result = evaluation.run(cases=cases, print_results=True)
    returned = len(result.results) if result else 0
    print(f"Grades returned: {returned}/{len(cases)}")
    if result and returned == len(cases):
        print(f"Pass rate: {result.pass_rate:.1f}%")
    else:
        print("Incomplete batch. Check the missing grades before comparing runs.")

    print("Database Results:")
    eval_runs = db.get_eval_runs()
    print(f"Total evaluations stored: {len(eval_runs)}")
    if eval_runs:
        latest = eval_runs[0]
        print(f"Run ID: {latest.run_id}")
        print(f"Cases evaluated: {returned}")
