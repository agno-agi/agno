"""Keep calculator calls with their results when summarizing older turns."""

from agno.agent import Agent
from agno.compaction import Compaction
from agno.db.sqlite import SqliteDb
from agno.tools.calculator import CalculatorTools

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=SqliteDb(db_url="sqlite:///:memory:"),
        add_history_to_context=True,
        session_id="packing",
        compaction=Compaction(compact_at_tokens=1_600, uncompacted_runs=1),
        tools=[CalculatorTools(include_tools=["multiply"])],
        instructions="""\
Use multiply to find the total number of packs.
Return the total and the batch name in one sentence.
""",
    )
    for batch in ("North", "West", "East", "South"):
        labels = "\n".join(
            f"Box {number} goes to the {batch} depot. Keep upright."
            for number in range(1, 51)
        )
        reply = agent.run(
            f"There are 50 boxes with 12 packs each. How many packs?\n{labels}"
        )
        reply.raise_for_status()
        print(reply.content)
        if reply.compaction:
            record = reply.compaction
            print("Messages summarized:", record.messages_compacted)
            print("Tokens before and after:", record.tokens_before, record.tokens_after)

    messages = agent.get_session_messages(skip_roles=["system"])
    print("Stored tool requests:", sum(len(m.tool_calls or []) for m in messages))
    print("Stored tool results:", sum(m.role == "tool" for m in messages))
