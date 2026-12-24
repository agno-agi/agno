"""Catalog a book, then use the same team to extract its author."""

from agno.agent import Agent
from agno.team import Team
from pydantic import BaseModel


class Author(BaseModel):
    name: str
    age: int


class Book(BaseModel):
    title: str
    author: str
    year: int


librarian = Agent(
    name="Librarian",
    model="openai:gpt-6.1-terra",
    role="Read a catalog note and extract only the facts requested.",
)
team = Team(model="openai:gpt-6.1-terra", members=[librarian], output_schema=Author)

if __name__ == "__main__":
    note = "Ada Rivers, age 37, published Night Bus in 2024."

    book = team.run(f"Catalog the book. {note}", output_schema=Book)
    book.raise_for_status()
    if isinstance(book.content, Book):
        print(f"{book.content.title} ({book.content.year}) by {book.content.author}")
    else:
        print(book.get_content_as_string())

    # The next run uses the team's original Author schema.
    author = team.run(f"Find the author. {note}")
    author.raise_for_status()
    if isinstance(author.content, Author):
        print(f"{author.content.name} was {author.content.age} at publication.")
    else:
        print(author.get_content_as_string())
