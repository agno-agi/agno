"""Score support replies against five requirements and inspect the judge's reasons."""

from agno.agent import Agent
from agno.environments import Environment, Task, run_rollouts
from agno.models.openai import OpenAIResponses
from agno.scorer import JudgeScorer

agent = Agent(
    model=OpenAIResponses(id="gpt-6.1-terra", reasoning_effort="low"),
    instructions="""\
Rewrite the draft support reply you are given. Open by acknowledging how the
situation feels for the customer, and apologize once without blaming anyone. Keep
every factual commitment from the draft (amounts, dates, order ids) exactly as
stated. End with one concrete next step and when it will happen. Stay under 40
words.
""",
)

rubric = (
    "The output is a rewritten customer-support reply. It must: "
    "(1) acknowledge the customer's frustration in the first sentence, "
    "(2) apologize without blaming the customer or a third party, "
    "(3) preserve every factual commitment from the draft (amounts, dates, "
    "order ids) exactly, "
    "(4) end with one concrete next step and a timeframe, "
    "(5) stay under 40 words. "
    "Score 9-10 only if all five hold; missing commitments or invented "
    "facts cap the score at 4."
)

env = Environment(
    name="support-reply-rewrite",
    agent=agent,
    tasks=(
        Task(
            input=(
                "Draft reply: 'We told you already, the refund of $42.50 for "
                "order A-1001 takes 5-7 business days. Please stop emailing "
                "about it.'"
            ),
            id="hostile-draft",
        ),
        Task(
            input=(
                "Draft reply: 'Your package is lost, not much we can do. "
                "Carrier says maybe file a claim? Order A-1003, worth $180.'"
            ),
            id="shrug-draft",
        ),
        Task(
            input=(
                "Draft reply: 'Orders A-1042 and A-1043, placed 2026-06-28: the "
                "2026-07-14 outage erased two days of edits. We restored the "
                "2026-07-12 backup, refunded $42.50 and $18.90, and applied a "
                "$15.75 credit.'"
            ),
            id="bad-news-draft",
        ),
    ),
    scorer=JudgeScorer(
        model=OpenAIResponses(id="gpt-6.1-terra"),
        criteria=rubric,
        mode="numeric",
        threshold=9,
    ),
)

if __name__ == "__main__":
    # Three drafts, four attempts each and a judge call for each reply.
    results = run_rollouts(env, k=4)

    print(results)
    print()

    summary = results.summary()
    print(f"pass rate at threshold 9: {summary['pass_rate']}")
    print(f"mean judge value (normalized): {summary['mean_value']}")

    zone_ids = [task["id"] for task in summary["tasks"] if task["learning_zone"]]
    print(f"learning zone tasks: {zone_ids}")

    print()
    results.print_report()
