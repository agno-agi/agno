"""Pass a PDF URL to OpenAI Responses and inspect the saved web citations.

Install sqlalchemy. The agent uses a public PDF and web search. The
temporary SQLite database holds the run until the script exits.
"""

from contextlib import closing
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.media import File

if __name__ == "__main__":
    with (
        TemporaryDirectory() as directory,
        closing(SqliteDb(db_file=f"{directory}/chat.db")) as db,
    ):
        agent = Agent(
            model="openai:gpt-6.1-terra",
            db=db,
            session_id="recipes",
            tools=[{"type": "web_search_preview"}],
        )

        agent.print_response(
            "Pick a recipe in the PDF. Search the web for a regional variation "
            "and cite the source.",
            files=[
                File(url="https://agno-public.s3.amazonaws.com/recipes/ThaiRecipes.pdf")
            ],
        )

        run = agent.get_last_run_output()
        if run and run.citations and run.citations.urls:
            for source in run.citations.urls:
                print(source.title, source.url)
        else:
            print("No web citations were returned.")
