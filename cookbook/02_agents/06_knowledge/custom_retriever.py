"""Search a short reading list with a custom knowledge retriever."""

from typing import Optional, Union

from agno.agent import Agent

articles = [
    {
        "title": "Python Basics",
        "content": "Use a list comprehension to transform items.",
    },
    {"title": "Rust Basics", "content": "Use an iterator and map to transform items."},
]


def find_articles(
    query: str, num_documents: Optional[int] = None, **kwargs
) -> list[Union[dict, str]]:
    """Find articles by language name."""
    title = query.strip().casefold()
    matches = [
        article
        for article in articles
        if title and title in article["title"].casefold()
    ]
    results = matches[:num_documents]
    print("Matches:", [article["title"] for article in results])
    return list(results)


agent = Agent(
    model="openai:gpt-6.1-terra",
    knowledge_retriever=find_articles,
    instructions="""\
Search the reading list using just the language name.
Cite the article title or say that no article matched.
""",
)

if __name__ == "__main__":
    agent.print_response(
        "What does the Python article suggest for transforming items?", stream=True
    )
