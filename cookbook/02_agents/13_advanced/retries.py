"""Retry a workshop announcement if the model service is temporarily unavailable."""

from agno.agent import Agent

agent = Agent(
    model="openai:gpt-6.1-terra",
    retries=3,
    delay_between_retries=1,
    exponential_backoff=True,
)

if __name__ == "__main__":
    response = agent.run("Write a reminder for a 10 AM workshop in Room 8.")
    response.raise_for_status()
    print(response.content)
