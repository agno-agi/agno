"""Look up one part in a catalog that is too large for the transcript."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb

CATALOG = "\n".join(
    f"SKU-{i:05d}\tpart-{i % 37}\tqty={i * 7 % 91}\twarehouse={'ABCDE'[i % 5]}"
    for i in range(1, 4001)
)


def fetch_catalog() -> str:
    """Fetch the full parts catalog as a tab-separated table.

    Returns:
        str: one row per SKU.
    """
    return CATALOG


if __name__ == "__main__":
    db = SqliteDb(db_url="sqlite:///:memory:")
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[fetch_catalog],
        offload_tool_results=True,
    )
    output = agent.run(
        "Fetch the catalog, then tell me which warehouse SKU-00042 is in and how "
        "many rows the catalog has. Use search_result to locate the part.",
        session_id="offloading-basic",
    )
    output.raise_for_status()
    print(output.content)

    for message in output.messages or []:
        if message.role == "tool" and message.tool_name == "fetch_catalog":
            print("\nSaved tool message")
            print(
                f"tool message length: {len(str(message.content))} chars (the full result was {len(CATALOG)})"
            )
            print(str(message.content)[:400])
            break
    else:
        raise RuntimeError(
            "No catalog to inspect. Check whether the agent called fetch_catalog."
        )
