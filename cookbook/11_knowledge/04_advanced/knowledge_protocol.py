"""Implement KnowledgeProtocol for a searchable glossary with sync and async retrieval."""

import re
from typing import Callable

from agno.agent import Agent
from agno.knowledge.document import Document
from agno.knowledge.protocol import KnowledgeProtocol


class Glossary(KnowledgeProtocol):
    def __init__(self, entries: dict[str, str]):
        self.entries = entries

    def build_context(self, **kwargs) -> str:
        return "Look up the programming language in the glossary before answering."

    # The agent's built-in search tool calls retrieve or aretrieve.
    def get_tools(self, **kwargs) -> list[Callable]:
        return []

    async def aget_tools(self, **kwargs) -> list[Callable]:
        return self.get_tools(**kwargs)

    def retrieve(self, query: str, **kwargs) -> list[Document]:
        words = set(re.findall(r"\w+", query.lower()))
        return [
            Document(name=name, content=definition)
            for name, definition in self.entries.items()
            if name.lower() in words
        ][: kwargs.get("max_results", 5)]

    async def aretrieve(self, query: str, **kwargs) -> list[Document]:
        return self.retrieve(query, **kwargs)


if __name__ == "__main__":
    glossary = Glossary(
        {
            "Python": "Python is a high-level programming language.",
            "TypeScript": "TypeScript adds static types to JavaScript.",
            "Rust": "Rust is a systems language focused on safety and performance.",
        }
    )
    agent = Agent(model="openai:gpt-6.1-terra", knowledge=glossary)
    agent.print_response(
        "Look up Rust and TypeScript. What does each focus on?", stream=True
    )
