"""Keep follow-up suggestions within a Python documentation assistant's scope."""

from agno.agent import Agent, FollowupConfig

if __name__ == "__main__":
    agent = Agent(
        model="openai:gpt-6.1-terra",
        instructions="""Help readers use the Python documentation.
Briefly decline unrelated requests.""",
        followups=FollowupConfig(
            max_followups=3,
            instructions="""Suggest only questions about Python documentation.
Do not repeat an unrelated request.""",
        ),
    )
    response = agent.run("Write a sea poem.")
    response.raise_for_status()
    print(response.content)
    if not response.followups:
        print("No follow-up suggestions.")
    for question in response.followups or []:
        print("-", question)
