"""Serve a LangGraph search loop and keep its conversations in PostgreSQL."""

from functools import cache

import uvicorn
from agno.db.postgres import PostgresDb
from agno.os import AgentOS
from fastapi import FastAPI


def search_web(query: str) -> list[dict]:
    """Find up to three public pages with titles, snippets and source URLs."""
    from ddgs import DDGS

    return DDGS().text(query, max_results=3)


def create_app() -> FastAPI:
    from agno.agents.langgraph import LangGraphAgent
    from langchain_core.tools import tool
    from langchain_openai import ChatOpenAI
    from langgraph.graph import MessagesState, StateGraph
    from langgraph.prebuilt import ToolNode, tools_condition

    tools = [tool(search_web)]

    # Bind on first use so discovery works before a model key is configured.
    @cache
    def get_model():
        return ChatOpenAI(model="gpt-6.1-terra").bind_tools(tools)

    def chatbot(state: MessagesState):
        return {"messages": [get_model().invoke(state["messages"])]}

    graph = StateGraph(MessagesState)
    graph.add_node("chatbot", chatbot)
    graph.add_node("tools", ToolNode(tools))
    graph.set_entry_point("chatbot")
    graph.add_conditional_edges("chatbot", tools_condition)
    graph.add_edge("tools", "chatbot")

    agent = LangGraphAgent(
        name="LangGraph Search Agent",
        graph=graph.compile(),
        db=PostgresDb(db_url="postgresql+psycopg://ai:ai@localhost:5532/ai"),
    )
    return AgentOS(agents=[agent]).get_app()


if __name__ == "__main__":
    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
