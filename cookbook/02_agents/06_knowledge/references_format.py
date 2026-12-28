"""Inspect the YAML references returned by an agent's search tool."""

from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge


def main() -> None:
    from agno.vectordb.lancedb import LanceDb, SearchType

    with TemporaryDirectory() as directory:
        knowledge = Knowledge(
            vector_db=LanceDb(
                uri=directory,
                table_name="recipes",
                search_type=SearchType.hybrid,
            ),
        )
        knowledge.insert(
            name="Coconut soup",
            text_content=(
                "For tom kha gai, simmer sliced galangal and lemongrass in stock. "
                "Add coconut milk and cooked chicken. Finish with lime juice off the heat."
            ),
        )

        agent = Agent(
            model="openai:gpt-6.1-terra",
            knowledge=knowledge,
            search_knowledge=True,
            references_format="yaml",
            instructions="Search the recipe index and cite the recipe by name.",
        )
        response = agent.run("When should I add lime juice to tom kha gai?")
        response.raise_for_status()
        for tool in response.tools or []:
            if tool.tool_name == "search_knowledge_base":
                print("References sent to the model")
                print(tool.result)
        print(response.content)


if __name__ == "__main__":
    main()
