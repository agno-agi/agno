"""Add a contact with one SQLite connection and look it up through a read-only one."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.context.database import DatabaseContextProvider
from agno.models.openai import OpenAIResponses
from sqlalchemy import create_engine, text


async def main() -> None:
    with TemporaryDirectory() as directory:
        path = Path(directory) / "contacts.sqlite"
        writer = create_engine(f"sqlite:///{path}")
        # SQLite enforces read-only access for the query tool.
        reader = create_engine(f"sqlite:///{path.as_uri()}?mode=ro&uri=true")
        try:
            with writer.begin() as connection:
                connection.execute(
                    text(
                        "CREATE TABLE contacts (name TEXT, email TEXT PRIMARY KEY, role TEXT)"
                    )
                )
                connection.execute(
                    text(
                        "INSERT INTO contacts VALUES ('Ada Lovelace', 'ada@example.com', 'engineer')"
                    )
                )

            contacts = DatabaseContextProvider(
                id="contacts",
                sql_engine=writer,
                readonly_engine=reader,
                model=OpenAIResponses(id="gpt-6.1-terra"),
            )
            agent = Agent(
                model="openai:gpt-6.1-terra",
                tools=contacts.get_tools(),
                instructions=contacts.instructions(),
            )
            await agent.aprint_response(
                "Use update_contacts to add Grace Hopper, grace@example.com, "
                "with the role admiral.",
                stream=True,
            )
            await agent.aprint_response(
                "Use query_contacts to list all names and roles in the contacts table.",
                stream=True,
            )

            with reader.connect() as connection:
                for row in connection.execute(
                    text("SELECT name, role FROM contacts ORDER BY name")
                ):
                    print(f"{row.name} — {row.role}")
        finally:
            reader.dispose()
            writer.dispose()


if __name__ == "__main__":
    asyncio.run(main())
