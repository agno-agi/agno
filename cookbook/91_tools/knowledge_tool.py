"""Add two approved facts in Python and search them with a read-only agent."""

from contextlib import closing
from os import getenv

from agno.agent import Agent
from agno.knowledge.knowledge import Knowledge
from agno.team import Team

if __name__ == "__main__":
    if not getenv("OPENAI_API_KEY"):
        raise SystemExit("Set OPENAI_API_KEY for embeddings and the agent.")

    from agno.vectordb.qdrant import Qdrant

    with closing(Qdrant(collection="pet-hotel", location=":memory:")) as vectors:
        knowledge = Knowledge(name="Pet hotel", vector_db=vectors)
        agent = Agent(
            name="Receptionist",
            model="openai:gpt-6.1-terra",
            knowledge=knowledge,
            search_knowledge=True,
            update_knowledge=False,
            tool_call_limit=1,
            instructions="""\
Search the hotel policies once for both check-in and pickup.
Answer from those records alone. Mention any missing times.
""",
        )
        team = Team(
            name="Front desk",
            model="openai:gpt-6.1-terra",
            members=[agent],
            knowledge=knowledge,
            update_knowledge=False,
        )

        # Both writers use the same store. The model only gets the search tool.
        agent.add_to_knowledge(query="Check-in", result="Check-in starts at 2 PM.")
        team.add_to_knowledge(query="Pickup", result="Pickup ends at 6 PM.")
        if vectors.get_count() != 2:
            raise RuntimeError("Could not index both hotel policies.")

        result = agent.run("When can I drop off and pick up my dog?")
        result.raise_for_status()
        if not result.tools:
            raise RuntimeError("The agent skipped the policy search.")
        for call in result.tools:
            if (
                call.tool_call_error
                or not call.result
                or call.result.startswith(("Error", "No documents"))
            ):
                raise RuntimeError("Could not retrieve the hotel policies.")
        print(result.content)
