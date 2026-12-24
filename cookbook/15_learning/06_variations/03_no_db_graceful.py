"""See what a second session knows when the agent has no database."""

from agno.agent import Agent
from agno.learn import LearningMachine

# Deliberately omit db. Agno skips learning and can still answer each request.
agent = Agent(
    model="openai:gpt-6.1-terra",
    learning=LearningMachine(user_profile=True),
)

if __name__ == "__main__":
    user_id = "eve@example.com"
    agent.print_response(
        "My name is Eve.", user_id=user_id, session_id="introduction", stream=True
    )
    print("Learning enabled", agent.learning_machine is not None)
    agent.print_response(
        "Do you know my name? Say if you don't.",
        user_id=user_id,
        session_id="follow-up",
        stream=True,
    )
