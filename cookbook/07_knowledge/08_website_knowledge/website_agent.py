"""Sync a website once, then answer questions from its published pages."""

from os import environ
from sys import argv

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.knowledge import WebsiteKnowledge
from agno.knowledge.embedder.openai import OpenAIEmbedder

db = PostgresDb(db_url=environ["DB_URL"])
website = WebsiteKnowledge(
    name="Agno Website",
    url="https://www.agno.com",
    db=db,
    embedder=OpenAIEmbedder(id="text-embedding-3-small"),
)

search = website.search_tool(name="search_website")
read = website.read_tool(name="read_page")

agent = Agent(
    name="Website Agent",
    model="openai:gpt-6.1-terra",
    db=db,
    context=website.context(include_previous_query=True),
    tools=[search, read],
    instructions="Answer from the published pages and cite their exact URLs.",
)


if __name__ == "__main__":
    question = "What does the free plan include?"
    if "--refresh" in argv:
        report = website.refresh()
        print(report)
        if report.status == "partial":
            raise SystemExit("Check the failed pages before continuing.")
    elif "--search" in argv:
        result = search.invoke(query=question)
        print(result.content)
        if not result.is_error and result.structured_content["results"]:
            hit = result.structured_content["results"][0]
            page = read.invoke(path=hit["path"], revision=hit["revision"])
            print(page.content)
    else:
        agent.print_response(question, stream=True)
