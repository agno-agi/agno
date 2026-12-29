"""A crashed background run picks up from its last checkpoint.

An agent with checkpoint="tool-batch" saves its run after every batch of tool
calls. On a durable queue that allows a second attempt, the worker that takes
over a crashed run continues from that save: the tool batches that finished
are kept, and the batch that was running when the worker died runs again.
Without a checkpoint the second attempt starts over from the original message.

The agent below does two steps, one tool call each. The second step is slow,
so there is time to kill the server while it runs.

Try it:
1. Start this app. It prints its process id.
2. Submit a background run:
   curl -X POST localhost:7777/agents/billing-agent/runs \
        -F "message=Bill Acme Corp" -F "background=true" -F "stream=false"
   -> 202 with run_id and session_id.
3. Wait for "send_invoice started" in the server output, then kill the server:
   kill -9 <pid>
   The first step is saved. The second was cut off.
4. Start the app again. About 15 seconds after the kill (lock_grace_seconds)
   the worker takes the run over. The output shows "send_invoice started"
   again and no second "create_invoice ran".
5. Poll GET /agents/billing-agent/runs/{run_id}?session_id={session_id}.
   The run is COMPLETED under the same run_id, with one create_invoice result
   in its messages.

What still repeats: the step that was running when the server died. Here that
is send_invoice, which started twice. The queue fences the run row and the
event stream, not what a tool did outside them. A tool that sends email or
takes a payment should pass an idempotency key that stays the same across
attempts (the run_id works), or check whether its earlier call went through.

max_attempts=1 turns off automatic retries only. An operator requeue
(POST /queue/jobs/{id}/requeue) of a run that failed after its only attempt
resumes the same way, so reconcile what the cut-off step did before you
requeue it.

Requirements:
- PostgreSQL running (./cookbook/scripts/run_pgvector.sh)
- OPENAI_API_KEY set
"""

import asyncio
from os import getenv, getpid

from agno.agent import Agent
from agno.db.postgres import PostgresDb
from agno.models.openai import OpenAIResponses
from agno.os import AgentOS, QueueConfig

db = PostgresDb(
    db_url=getenv("DATABASE_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai")
)


def create_invoice(customer: str) -> str:
    """Create an invoice for a customer and return its id."""
    print(f"create_invoice ran for {customer}")
    return f"Invoice INV-1001 created for {customer}"


async def send_invoice(invoice_id: str) -> str:
    """Send an invoice by its id. Takes about 30 seconds."""
    print(f"send_invoice started for {invoice_id}")
    await asyncio.sleep(30)
    print(f"send_invoice finished for {invoice_id}")
    return f"Invoice {invoice_id} sent"


agent = Agent(
    name="Billing Agent",
    id="billing-agent",
    model=OpenAIResponses(id="gpt-5.6-luna"),
    instructions=[
        "To bill a customer, first create the invoice, then send it by its id.",
        "Finish with one line saying what was done.",
    ],
    tools=[create_invoice, send_invoice],
    # Save the run after every batch of tool calls
    checkpoint="tool-batch",
    db=db,
)

agent_os = AgentOS(
    description="AgentOS whose queue retries resume from the last checkpoint",
    agents=[agent],
    db=db,
    queue=QueueConfig(
        durable=True,
        # A second attempt for a run whose worker was lost
        max_attempts=2,
        # How long a silent worker keeps its run before another takes it over
        lock_grace_seconds=15,
    ),
)
app = agent_os.get_app()


if __name__ == "__main__":
    print(f"Server process id: {getpid()}")
    agent_os.serve(app="resume_from_checkpoint:app")
