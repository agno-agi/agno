"""Stream a rail travel tip from a one-node LangGraph chatbot."""

from agno.agents.langgraph import LangGraphAgent
from langchain_openai import ChatOpenAI
from langgraph.graph import MessagesState, StateGraph


def build_graph():
    model = ChatOpenAI(model="gpt-6.1-terra")

    def chatbot(state: MessagesState):
        return {"messages": [model.invoke(state["messages"])]}

    graph = StateGraph(MessagesState)
    graph.add_node("chatbot", chatbot)
    graph.set_entry_point("chatbot")
    return graph.compile()


if __name__ == "__main__":
    agent = LangGraphAgent(name="Rail guide", graph=build_graph())
    agent.print_response("Give one tip for changing trains in Tokyo.", stream=True)
