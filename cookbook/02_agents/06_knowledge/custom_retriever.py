"""Search a short reading list with a custom knowledge retriever."""

from argparse import ArgumentParser

from agno.agent import Agent

articles = [
    {
        "title": "Python Basics",
        "content": "Use a list comprehension to transform items.",
    },
    {"title": "Rust Basics", "content": "Use an iterator and map to transform items."},
]


def find_articles(
    query: str, num_documents: int | None = None, **kwargs
) -> list[dict | str]:
    """Find articles by language name."""
    title = query.strip().casefold()
    matches = [
        article
        for article in articles
        if title and title in article["title"].casefold()
    ]
    results = matches[:num_documents]
    print("Matches:", [article["title"] for article in results])
    for article in results:
        print(article["content"])
    return list(results)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--search",
        metavar="LANGUAGE",
        help="Run just the local search without a model.",
    )
    args = parser.parse_args()

    if args.search is not None:
        find_articles(args.search)
    else:
        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge_retriever=find_articles,
            instructions="""\
Search the reading list using just the language name.
Cite the article title or say that no article matched.
""",
        )
        agent.print_response(
            "What does the Python article suggest for transforming items?", stream=True
        )
