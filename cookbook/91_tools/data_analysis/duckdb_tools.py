"""Ask for the average movie rating using a fixed query in DuckDB."""

from agno.agent import Agent

if __name__ == "__main__":
    import duckdb
    from agno.tools.duckdb import DuckDbTools

    with duckdb.connect(
        ":memory:", config={"enable_external_access": False}
    ) as connection:
        connection.execute("""
            CREATE TABLE movies AS
            SELECT * FROM (VALUES
                ('Paper Moonlight', 8.2), ('Quiet River', 9.0), ('Night Map', 8.3)
            ) AS films(title, rating)
        """)
        movies = DuckDbTools(connection=connection)

        def movie_ratings() -> str:
            """Return the movie count and mean rating across the collection."""
            return movies.run_query(
                "SELECT COUNT(*) AS films, AVG(rating) AS mean_rating FROM movies"
            )

        # Expose this query without giving the agent a general SQL prompt.
        agent = Agent(model="openai:gpt-6.1-terra", tools=[movie_ratings])
        result = agent.run(
            "Use movie_ratings to find the mean rating and how many films it covers."
        )
        result.raise_for_status()
        if not result.tools:
            raise RuntimeError("The agent skipped the movie query.")
        print(result.content)
