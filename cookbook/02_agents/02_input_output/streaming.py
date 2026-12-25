"""Display a response as it arrives."""

from agno.agent import Agent

agent = Agent(model="openai:gpt-6.1-terra")

if __name__ == "__main__":
    agent.print_response(
        "Explain concurrency and parallelism using a restaurant kitchen.",
        stream=True,
    )
