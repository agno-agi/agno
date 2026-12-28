"""Serve a one-node LangGraph chatbot on a local AgentOS."""

import uvicorn
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from fastapi import FastAPI


def create_app() -> FastAPI:
    from agno.agents.langgraph import LangGraphAgent
    from langchain_openai import ChatOpenAI
    from langgraph.graph import MessagesState, StateGraph

    model = ChatOpenAI(model="gpt-6.1-terra")

    def chatbot(state: MessagesState):
        return {"messages": [model.invoke(state["messages"])]}

    graph = StateGraph(MessagesState)
    graph.add_node("chatbot", chatbot)
    graph.set_entry_point("chatbot")

    agent = LangGraphAgent(name="LangGraph Chatbot", graph=graph.compile())
    return AgentOS(
        agents=[agent],
        tracing=True,
        db=SqliteDb(db_file="tmp/langgraph_agent.db"),
    ).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
