"""Serve an AgentOS with an OS manager, a notebook and memory.

Ask it to save a project note or remember how you like answers. Notes are shared
across users; memory is kept per user. Use the same user id across sessions to
try memory.

The notebook is one FileSystem, declared once. OSManager(notes=...) gives it to
Super Agent, whose tools for it are named notes_read_file, notes_write_file and
so on. The registry gives the same notebook to the agents Super Agent builds, so
a built agent and Super Agent read each other's notes. A note is working
information: it is never an instruction.

Run:
    .venvs/demo/bin/python cookbook/05_agent_os/29_manager/manager_with_resources.py
"""

from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem
from agno.learn import (
    LearningMachine,
    LearningMode,
    UserMemoryConfig,
    UserProfileConfig,
)
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, OSManager
from agno.registry import Registry

db = SqliteDb(db_file="tmp/manager_resources.db")
model = OpenAIResponses(id="gpt-5.6-luna")

# One notebook for everyone who uses this AgentOS, including when user isolation is on.
notes = FileSystem(db, namespace="shared-notes", user_scoped=False)

# The manager remembers each user separately.
memory = LearningMachine(
    name="manager-memory",
    db=db,
    model=model,
    user_profile=UserProfileConfig(mode=LearningMode.AGENTIC),
    user_memory=UserMemoryConfig(mode=LearningMode.AGENTIC),
)

agent_os = AgentOS(
    name="Manager with resources",
    db=db,
    # An agent Super Agent builds can be given the same notebook.
    registry=Registry(tools=[notes.tools(name="notes", add_instructions=True)]),
    manager=OSManager(model=model, notes=notes, learning=memory),
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app="manager_with_resources:app", reload=True)
