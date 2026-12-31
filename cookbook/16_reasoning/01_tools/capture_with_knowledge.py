"""Check reasoning content after a search in two delivery modes."""

from agno.agent import Agent
from agno.knowledge.embedder.openai import OpenAIEmbedder
from agno.knowledge.knowledge import Knowledge
from agno.run.agent import RunEvent
from agno.tools.knowledge import KnowledgeTools
from agno.vectordb.qdrant import Qdrant

if __name__ == "__main__":
    store = Qdrant(
        collection="workshop",
        location=":memory:",
        embedder=OpenAIEmbedder(id="text-embedding-3-small"),
    )
    notes = Knowledge(vector_db=store)
    notes.insert(
        name="Workshop booking",
        text_content="The Cedar room holds 18 people. The Oak room holds 30. "
        "Both have a projector, but only Cedar has a whiteboard.",
    )
    if not store.get_count():
        raise SystemExit(
            "The workshop index is empty. Check OPENAI_API_KEY and the embedding request."
        )

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[KnowledgeTools(knowledge=notes)],
        instructions="""\
Use think to list requirements, search the booking notes, then use analyze to check the results.
Explain which constraints you can meet and what needs to change.
""",
    )
    question = "Which room can host 24 people with a projector and a whiteboard?"

    print("Single response")
    response = agent.run(question)
    response.raise_for_status()
    print(response.content)
    print("Reasoning characters returned:", len(response.reasoning_content or ""))

    print("Streamed response")
    for event in agent.run(question, stream=True, stream_events=True):
        if event.event == RunEvent.run_error:
            raise RuntimeError(event.content)
        if event.event == RunEvent.run_cancelled:
            raise RuntimeError(event.reason)
        if event.event == RunEvent.run_content and event.content:
            print(event.content, end="", flush=True)
        if event.event == RunEvent.run_completed:
            print(
                "\nReasoning characters returned:", len(event.reasoning_content or "")
            )
            break
    else:
        raise RuntimeError("The stream ended without a completion event.")
