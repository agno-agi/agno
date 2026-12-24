"""Combine a local upgrade guide, a release database and a public web search."""

import asyncio
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.context.database import DatabaseContextProvider
from agno.context.fs import FilesystemContextProvider
from agno.context.web import ExaMCPBackend, WebContextProvider
from agno.models.openai import OpenAIResponses
from sqlalchemy import create_engine


async def main() -> None:
    with TemporaryDirectory() as directory:
        guides = Path(directory) / "guides"
        guides.mkdir()
        (guides / "upgrade.md").write_text(
            "# Upgrade checklist\n\nTarget version 2.1 of our sample app. "
            "Check its Python requirement before upgrading.\n",
            encoding="utf-8",
        )
        path = Path(directory) / "releases.sqlite"
        with closing(sqlite3.connect(path)) as connection:
            connection.execute(
                "CREATE TABLE releases (version TEXT, python_version TEXT)"
            )
            connection.executemany(
                "INSERT INTO releases VALUES (?, ?)", [("2.0", "3.11"), ("2.1", "3.12")]
            )
            connection.commit()

        model = OpenAIResponses(id="gpt-6.1-terra")
        files = FilesystemContextProvider(id="guides", root=guides, model=model)
        web = WebContextProvider(backend=ExaMCPBackend(), model=model)
        reader = create_engine(f"sqlite:///{path.as_uri()}?mode=ro&uri=true")
        releases = DatabaseContextProvider(
            id="releases",
            sql_engine=reader,
            readonly_engine=reader,
            write=False,
            model=model,
        )
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[*files.get_tools(), *releases.get_tools(), *web.get_tools()],
            instructions="""\
Use query_guides for the local upgrade checklist and query_releases for version requirements.
Use query_web only for public Python documentation. Cite each source.
""",
        )

        try:
            await web.asetup()
            await agent.aprint_response(
                "Which app version does the guide target? Which Python version "
                "does it require? Find one new feature in that Python version on docs.python.org.",
                stream=True,
            )
        finally:
            reader.dispose()
            await web.aclose()


if __name__ == "__main__":
    asyncio.run(main())
