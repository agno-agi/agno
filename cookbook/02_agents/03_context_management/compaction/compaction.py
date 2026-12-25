"""Summarize earlier travel plans and check whether the agent recalls the budget."""

from agno.agent import Agent
from agno.compaction import Compaction
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        add_history_to_context=True,
        session_id="kyoto",
        compaction=Compaction(uncompacted_runs=1),
    )
    for question in (
        "Our Kyoto trip budget is $4,000. Suggest a three-day itinerary.",
        "Which neighborhoods are easiest to explore by bike?",
        "Suggest a rainy day alternative.",
    ):
        reply = agent.run(question)
        reply.raise_for_status()
        print(reply.content)

    result = agent.compact()
    print("Compaction:", result.status.value, result.message)
    if result.record:
        print("Archived:", result.record.archived)
        print("Summary:", result.record.summary)

    agent.print_response("What was my budget?", stream=True)
    print("Messages in the full history:", len(agent.get_chat_history()))
