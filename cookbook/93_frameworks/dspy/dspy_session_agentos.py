"""Serve a DSPy research assistant and keep its conversations in PostgreSQL."""

import uvicorn
from agno.db.postgres import PostgresDb
from agno.os import AgentOS
from fastapi import FastAPI


def search_web(query: str) -> str:
    """Find up to three public pages and include the source URLs."""
    from ddgs import DDGS

    results = DDGS().text(query, max_results=3)
    if not results:
        return f"No results found for: {query}"
    return "\n\n".join(f"{r['title']} ({r['href']})\n{r['body']}" for r in results)


def create_app() -> FastAPI:
    import dspy
    from agno.agents.dspy import DSPyAgent

    agent = DSPyAgent(
        name="DSPy Search Agent",
        lm=dspy.LM("openai/gpt-6.1-terra"),
        program=dspy.ReAct("question -> answer", tools=[search_web], max_iters=5),
        db=PostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:5532/ai"),
    )
    return AgentOS(agents=[agent]).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
