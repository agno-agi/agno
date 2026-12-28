"""Route a LangGraph request to two tools with sample rail data."""

from agno.agents.langgraph import LangGraphAgent
from langchain_core.tools import tool
from langchain_openai import ChatOpenAI
from langgraph.graph import MessagesState, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition


@tool
def departure(city: str) -> str:
    """Look up a sample departure time for Kyoto or Osaka."""
    return {"kyoto": "10:15", "osaka": "11:30"}.get(
        city.strip().lower(), "Unknown city"
    )


@tool
def fare(city: str) -> str:
    """Look up a sample ticket price for Kyoto or Osaka."""
    return {"kyoto": "600 yen", "osaka": "900 yen"}.get(
        city.strip().lower(), "Unknown city"
    )


def build_graph():
    tools = [departure, fare]
    model = ChatOpenAI(model="gpt-6.1-terra").bind_tools(tools)

    def chatbot(state: MessagesState):
        return {"messages": [model.invoke(state["messages"])]}

    graph = StateGraph(MessagesState)
    graph.add_node("chatbot", chatbot)
    graph.add_node("tools", ToolNode(tools))
    graph.set_entry_point("chatbot")
    graph.add_conditional_edges("chatbot", tools_condition)
    graph.add_edge("tools", "chatbot")
    return graph.compile()


if __name__ == "__main__":
    agent = LangGraphAgent(name="Ticket desk", graph=build_graph())
    agent.print_response(
        "Use both tools to find the departure time and fare for Kyoto.", stream=True
    )
