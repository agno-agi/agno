"""Give a database writer one append-only tool for a temporary audit log."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.context.database import DatabaseContextProvider
from agno.models.openai import OpenAIResponses
from sqlalchemy import create_engine, text


async def main() -> None:
    with TemporaryDirectory() as directory:
        path = Path(directory) / "audit.sqlite"
        writer = create_engine(f"sqlite:///{path}")
        reader = create_engine(f"sqlite:///{path.as_uri()}?mode=ro&uri=true")

        def record_event(message: str) -> str:
            """Append one message to the audit log."""
            with writer.begin() as connection:
                connection.execute(
                    text("INSERT INTO audit_log (message) VALUES (:message)"),
                    {"message": message},
                )
            return "Recorded the event."

        try:
            with writer.begin() as connection:
                connection.execute(
                    text(
                        "CREATE TABLE audit_log (time DEFAULT CURRENT_TIMESTAMP, message TEXT)"
                    )
                )

            audit = DatabaseContextProvider(
                id="audit",
                sql_engine=writer,
                readonly_engine=reader,
                model=OpenAIResponses(id="gpt-6.1-terra"),
                write_tools=[record_event],
                write_instructions="""\
Use record_event to append one entry to the log.
Explain that existing entries cannot be edited or removed.
""",
                query_timeout=30,
            )
            agent = Agent(
                model="openai:gpt-6.1-terra",
                tools=audit.get_tools(),
                instructions=audit.instructions(),
            )
            await agent.aprint_response(
                "Use update_audit to log that the daily report was generated.",
                stream=True,
            )
            await agent.aprint_response(
                "Use query_audit to find the latest event in audit_log and its timestamp.",
                stream=True,
            )
            with reader.connect() as connection:
                for row in connection.execute(
                    text("SELECT time, message FROM audit_log")
                ):
                    print(f"{row.time} — {row.message}")
        finally:
            reader.dispose()
            writer.dispose()


if __name__ == "__main__":
    asyncio.run(main())
