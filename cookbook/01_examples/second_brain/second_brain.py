"""Save project notes and recall decisions in a fresh session over HTTP or MCP."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem
from agno.learn import (
    EntityMemoryConfig,
    LearningMachine,
    LearningMode,
    UserMemoryConfig,
    UserProfileConfig,
)
from agno.os import AgentOS

# Shared world, private self: notes live in the same shared namespace as the
# entities they document; profile and memory stay per-user.
db = SqliteDb(db_file="tmp/second_brain.db")
notes = FileSystem(db, namespace="brain")

brain = LearningMachine(
    db=db,
    user_profile=UserProfileConfig(mode=LearningMode.AGENTIC),  # private to each person
    user_memory=UserMemoryConfig(mode=LearningMode.AGENTIC),  # private to each person
    entity_memory=EntityMemoryConfig(namespace="global"),  # shared by the team
)

second_brain = Agent(
    db=db,
    id="second-brain",
    name="Second Brain",
    model="openai:gpt-6.1-terra",
    learning=brain,
    tools=[notes.tools()],
    instructions=f"""\
Remember the owner's projects and decisions. Keep answers under three sentences.

Save decisions and their reasoning in a dated note at notes/<topic>.md.
Index each project as an entity with its current facts and the note path.
Record dated events separately from current facts.
When a fact changes, update both the entity and the affected note.
Use the owner's profile for preferences and user memory for private observations.
Keep confidences out of shared notes and entities.

When asked about a decision, follow the entity's pointer and read the note.
If you find nothing, say which entities and notes you checked.

{notes.instructions()}
""",
    user_id="owner",
    add_history_to_context=True,
    add_datetime_to_context=True,
)

agent_os = AgentOS(
    db=db,
    tracing=True,
    mcp=True,
    agents=[second_brain],
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1")
