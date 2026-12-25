"""Ask the agent to save a preferred name and inspect its tool choices."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.learn import LearningMachine, LearningMode, UserProfileConfig

if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/learning/01_1b_user_profile_agentic.db")
    user_id = "bob@example.com"
    learning = LearningMachine(
        user_profile=UserProfileConfig(mode=LearningMode.AGENTIC)
    )
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        learning=learning,
    )

    for session_id, message in (
        ("session_1", "Please save my name, Robert Johnson, and call me Bob."),
        ("session_2", "What should you call me?"),
    ):
        print(message)
        result = agent.run(message, user_id=user_id, session_id=session_id)
        result.raise_for_status()
        print(result.content)
        print("Tools used", [tool.tool_name for tool in result.tools or []])
        profile = learning.recall(user_id=user_id).get("user_profile")
        print("Saved profile", profile.to_dict() if profile else "No profile yet.")
