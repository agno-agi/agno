"""Replay a train lookup, then change the destination at the same checkpoint."""

from agno.agents.langgraph import LangGraphAgent
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import START, MessagesState, StateGraph


def departures(state: MessagesState):
    platforms = {"Kyoto": 3, "Osaka": 5, "Tokyo": 8}
    city = state["messages"][-1].content
    answer = f"{city} leaves from platform {platforms[city]}."
    return {"messages": [AIMessage(content=answer)]}


if __name__ == "__main__":
    graph = StateGraph(MessagesState)
    graph.add_node("departures", departures)
    graph.set_entry_point("departures")
    agent = LangGraphAgent(
        name="Station board",
        graph=graph.compile(checkpointer=InMemorySaver()),
    )

    session_id = "sample-trip"
    for city in ("Kyoto", "Osaka"):
        result = agent.run(city, session_id=session_id)
        result.raise_for_status()
        print(result.content)

    # History is newest first. Find the state just before the first lookup.
    history = agent.get_state_history(session_id)
    first = next(s for s in reversed(history) if s.next == ("departures",))
    checkpoint_id = first.config["configurable"]["checkpoint_id"]
    replay = agent.replay(session_id, checkpoint_id, stream=False)
    replay.raise_for_status()
    print("Replay:", replay.content)

    # Reuse the message ID to replace the destination instead of appending a turn.
    original = first.values["messages"][-1]
    fork = agent.fork(
        session_id,
        checkpoint_id,
        values={"messages": [HumanMessage(id=original.id, content="Tokyo")]},
        as_node=START,
        stream=False,
    )
    fork.raise_for_status()
    print("Fork:", fork.content)
