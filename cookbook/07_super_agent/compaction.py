"""Store the original messages, then ask about a shipment after compaction."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.compaction import Compaction
from agno.db.sqlite import SqliteDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager

NOTE = " ".join(
    f"Line {i}: the review of shipment batch {i} found no blocking issue and the carrier confirmed the slot."
    for i in range(150)
)


def main() -> None:
    with TemporaryDirectory() as directory:
        db = SqliteDb(db_file=str(Path(directory) / "shipments.db"))
        agent_os = AgentOS(
            db=db,
            manager=OSManager(
                model=OpenAIResponses(id="gpt-6.1-terra"),
                access_docs=False,
                # Fold earlier messages into a summary, keeping the latest run intact.
                compaction=Compaction(compact_at_tokens=25_000, uncompacted_runs=1),
            ),
        )
        manager = agent_os.manager
        if manager is None:
            raise RuntimeError("Super Agent is disabled.")

        def ask(message: str):
            answer = manager.run(message, user_id="sam", session_id="shipment")
            answer.raise_for_status()
            return answer

        ask(
            "Keep these for later. The contact is Idris Okonkwo, the account number is "
            "77-4419-KX, and we ship on the 14th from the Rotterdam depot. Just confirm."
        )
        for number in range(1, 6):
            ask(f"Notes, part {number}. Reply only with 'noted'.\n\n{NOTE}")
            print(f"Sent notes part {number}")

        answer = ask(
            "Who is the contact, what is the account number, and when and from where do we ship?"
        )
        records = db.get_compactions_for_session("shipment")
        print("Compactions:", len(records))
        for record in reversed(records):
            print(
                f"Folded {record['messages_compacted']} messages "
                f"from {record['tokens_before']} to {record['tokens_after']} tokens."
            )

        for tool in answer.tools or []:
            if tool.tool_name == "search_compacted_history":
                print("Searched stored messages for", tool.tool_args)
        print(answer.content)


if __name__ == "__main__":
    main()
