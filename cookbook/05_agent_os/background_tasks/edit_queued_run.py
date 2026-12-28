"""Edit or delete a message that is still waiting in the AgentOS durable queue.

With QueueConfig(queue_per_session=True) a session runs one background run at
a time, so a second message sent while the first is running waits in the
queue. Until a worker picks it up, the user can still change their mind:

- Edit:   POST /agents/{agent_id}/runs/{run_id}/edit   -F "message=..."
  The run keeps its run_id and its place in the session's queue. Only the
  message changes.
- Delete: POST /agents/{agent_id}/runs/{run_id}/cancel
  The run becomes CANCELLED with cancellation_stage "PENDING" (it never
  started) and is left out of the history the model sees.

Both are refused once the run has started: edit answers 409, and cancel turns
into a normal stop of the running run. Teams and workflows have the same
routes under /teams/... and /workflows/....

Try it:
1. Start this app and send two messages to ONE session, back to back:
   curl -X POST localhost:7777/agents/editable-agent/runs \
        -F "message=Write a 300 word story about a lighthouse keeper" \
        -F "session_id=demo-session" -F "background=true" -F "stream=false"
   curl -X POST localhost:7777/agents/editable-agent/runs \
        -F "message=Now translate the story to French" \
        -F "session_id=demo-session" -F "background=true" -F "stream=false"
   -> both answer 202 with a run_id. The second run is PENDING: it waits for
      the first.
2. Edit the second message while the first run is still working:
   curl -X POST localhost:7777/agents/editable-agent/runs/{second_run_id}/edit \
        -F "message=Now translate the story to Spanish" -F "session_id=demo-session"
   -> 200 {"run_id": "...", "session_id": "demo-session", "status": "PENDING"}
3. Poll the second run:
   GET /agents/editable-agent/runs/{second_run_id}?session_id=demo-session
   While it waits, its input already reads "...to Spanish". When the first run
   completes, it runs and answers in Spanish.
4. Edit it again after it has started or finished:
   -> 409 "Run is no longer waiting in the queue and cannot be edited"
5. To delete a waiting message instead, cancel it:
   curl -X POST "localhost:7777/agents/editable-agent/runs/{run_id}/cancel?session_id=demo-session"

From Python, AgentOSClient has the same call:
   await client.edit_queued_agent_run("editable-agent", run_id, "new message", session_id="demo-session")

Requirements:
- PostgreSQL running (./cookbook/scripts/run_pgvector.sh); set DATABASE_URL to use another database
- OPENAI_API_KEY set
"""

from os import getenv

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, QueueConfig

db = PostgresDb(
    db_url=getenv("DATABASE_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai")
)

agent = Agent(
    name="Editable Agent",
    id="editable-agent",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    description="An agent whose waiting messages can be edited or deleted before they run",
    db=db,
    add_history_to_context=True,
)

agent_os = AgentOS(
    description="AgentOS durable queue with editable waiting messages",
    agents=[agent],
    db=db,
    queue=QueueConfig(
        durable=True,  # the queue table lives in the Postgres above
        queue_per_session=True,  # the default: a session's messages run one at a time, in order
    ),
)
app = agent_os.get_app()


if __name__ == "__main__":
    agent_os.serve(app="edit_queued_run:app", reload=True)
