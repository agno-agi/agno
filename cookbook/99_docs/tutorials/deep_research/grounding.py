"""Ground an analyst in a standing rule, a searchable report and a prior memo."""

from pathlib import Path

from agno.agent import Agent
from agno.knowledge import Knowledge
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.vectordb.chroma import ChromaDb


def read_prior_memo() -> str:
    """Read the previous quarter's Alder pilot memo."""
    return Path(__file__).with_name("prior_memo.md").read_text(encoding="utf-8")


if __name__ == "__main__":
    library = Knowledge(
        vector_db=ChromaDb(
            collection="alder_reports",
            embedder=OpenAIEmbedder(id="text-embedding-3-small"),
        )
    )
    library.insert(
        name="Delivery report",
        text_content="Alder delivered 42 of 50 orders on time this quarter. Six delays followed a supplier outage.",
    )
    analyst = Agent(
        model="openai:gpt-6.1-terra",
        knowledge=library,
        search_knowledge=True,
        tools=[read_prior_memo],
        instructions="""\
Flag on-time delivery below 90%. Search the library and read the prior memo.
Compare the two periods. Cite both sources and separate observations from hypotheses.
""",
    )
    result = analyst.run(
        "Has Alder's delivery performance improved enough to expand the pilot?"
    )
    result.raise_for_status()
    print("Sources requested", [tool.tool_name for tool in result.tools or []])
    if not {"read_prior_memo", "search_knowledge_base"}.issubset(
        {t.tool_name for t in result.tools or [] if not t.tool_call_error}
    ):
        raise RuntimeError("Both sources are required. Review the tool calls.")
    print(result.content)
