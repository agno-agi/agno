"""Ask about a national park and print three suggested follow-up questions."""

from agno.agent import Agent

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        followups=True,
        num_followups=3,
    )
    result = agent.run("What makes Acadia National Park distinctive?")
    result.raise_for_status()
    print(result.content)

    if not result.followups:
        raise RuntimeError("The run returned no follow-up suggestions.")
    print("Suggested questions")
    for number, question in enumerate(result.followups, 1):
        print(f"{number}. {question}")
