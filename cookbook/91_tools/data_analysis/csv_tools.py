"""Ask an agent to rank films, then check its answer with a fixed SQL query."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.tools.csv_toolkit import CsvTools

if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        films = Path(folder) / "films.csv"
        films.write_text(
            "title,genre,year,rating\n"
            "Paper Moonlight,Drama,2016,8.2\n"
            "Quiet River,Mystery,2015,9.0\n"
            "The Last Platform,Comedy,2016,8.0\n"
            "Night Map,Adventure,2016,8.7\n",
            encoding="utf-8",
        )

        # The agent can list files, inspect columns and read rows.
        csv = CsvTools(csvs=[films], enable_query_csv_file=False)
        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[csv],
            instructions="""\
List the available CSV files and inspect the column names.
Read the rows before answering. Include the genre and rating for each film.
""",
        )
        run = agent.run("Which 2016 films scored above 8? Rank them highest first.")
        run.raise_for_status()
        print(run.content)

        # Only the Python script supplies SQL to DuckDB.
        print("Check the ranking")
        print(
            csv.query_csv_file(
                csv_name="films",
                sql_query="SELECT title, genre, rating FROM films "
                "WHERE year = 2016 AND rating > 8 ORDER BY rating DESC",
            )
        )
