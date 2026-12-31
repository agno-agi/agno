"""Share a static value between the agent instructions and the question."""

from agno.agent import Agent

agent = Agent(
    model="openai:gpt-6.1-terra",
    dependencies={"reader": "Maya"},
    instructions="""Write for a reader named {reader}.
Tell the story in two sentences.""",
)

if __name__ == "__main__":
    agent.print_response("Tell a story about {reader} finding a hidden garden.")
