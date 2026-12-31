"""Send a queued message to the run that is executing, instead of waiting for it.

With a durable queue, a message sent while an agent works on the same session
waits its turn: it is a queued run behind the running one. The steer endpoint
can hand that queued run to the running run as a steer:

- interrupt=false ("after this step"): the run finishes the tool calls it is
  in, then reads the message before its next model call.
- interrupt=true ("now"): the run stops the tool calls it is in, gives each a
  result that says it was interrupted, and reads the message at once.

The queued run stays in the queue either way. When its turn comes, the worker
checks whether the running run took the message in:

- It did: the queued run is settled CANCELLED without executing. Its content
  says which run took its input. The message is in that run, under the queued
  run's id.
- It did not (the run had no step left, or ended first): the queued run
  executes as usual.

So the message is answered once, whichever happens.

Try it:
1. Start this app.
2. Submit a background run. The lookup takes 20 seconds:
   curl -X POST localhost:7777/agents/research-agent/runs \
        -F "message=Look up the Q3 report" -F "background=true" -F "stream=false"
   -> 202 with run_id and session_id.
3. While it works, send a second message to the same session:
   curl -X POST localhost:7777/agents/research-agent/runs \
        -F "message=Answer in French" -F "background=true" -F "stream=false" \
        -F "session_id={session_id}"
   -> 202 with status PENDING. Call its run_id the queued_run_id.
4. Hand the queued run to the running one:
   curl -X POST "localhost:7777/agents/research-agent/runs/{run_id}/steer?session_id={session_id}" \
        -F "queued_run_id={queued_run_id}" -F "interrupt=false"
   -> 202 with steer_id, which is the queued_run_id.
   With interrupt=true the lookup is stopped first. The agent then decides
   what to do: after "Answer in French" it starts the lookup again, after
   "Skip the report. Just say bonjour." it answers at once.
   Sent with interrupt=false and then again with interrupt=true, the message
   is still held once: the second call asks the run to take in at once what
   it was holding for after the step.
5. Poll GET /agents/research-agent/runs/{run_id}?session_id={session_id}.
   The run is COMPLETED and its answer is in French.
6. Poll the queued run the same way. It is CANCELLED, with the content
   "Delivered to run {run_id} as a steer". It never called the model.

Leave step 4 out and the second message runs as its own run after the first.

The queued run must wait behind the running run in the same session, be yours,
and carry a text input only. A queued run with session_state, dependencies or
other run settings is refused with 422 and runs as its own run. A pinned
version is fine when it is the version the running run executes.

Requirements:
- PostgreSQL running (./cookbook/scripts/run_pgvector.sh)
- OPENAI_API_KEY set
"""

import asyncio
from os import getenv

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, QueueConfig

db = PostgresDb(
    db_url=getenv("DATABASE_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai")
)


async def look_up_report(name: str) -> str:
    """Look a report up in the archive. Takes about 20 seconds."""
    print(f"look_up_report started for {name}")
    await asyncio.sleep(20)
    print(f"look_up_report finished for {name}")
    return f"{name}: revenue grew 12% and churn fell to 3%."


agent = Agent(
    name="Research Agent",
    id="research-agent",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    instructions=[
        "Look a report up when the user asks for one, then summarise it in two sentences.",
        "Follow every message the user sends, including ones that arrive while you work.",
    ],
    tools=[look_up_report],
    db=db,
)

agent_os = AgentOS(
    description="AgentOS where a queued message can be sent to the running run",
    agents=[agent],
    db=db,
    # One run per session at a time, in the order they were sent (the default).
    # Add redis="redis://..." so a steer reaches a run on another replica.
    queue=QueueConfig(durable=True),
)
app = agent_os.get_app()


if __name__ == "__main__":
    agent_os.serve(app="steer_queued_run:app")
