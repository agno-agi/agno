"""Build a two-step writing workflow that keeps the caller's workspace name."""

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.factory import RequestContext
from agno.os import AgentOS
from agno.workflow import Step, Workflow, WorkflowFactory

db = SqliteDb(id="workflow-factory-db", db_file="tmp/21_factories_workflow.db")


def build_content_pipeline(ctx: RequestContext) -> Workflow:
    """Build a tenant-aware draft-and-edit Workflow."""
    tenant = ctx.user_id or "anonymous"
    drafter = Agent(
        id="content-drafter",
        name="Content Drafter",
        model="openai:gpt-6.1-terra",
        instructions=f"""\
Draft concise content for tenant {tenant}.
Include the tenant name in the draft.
""",
    )
    editor = Agent(
        id="content-editor",
        name="Content Editor",
        model="openai:gpt-6.1-terra",
        instructions="""\
Edit the supplied draft for clarity.
Preserve the tenant name and return only the final version.
""",
    )
    return Workflow(
        name="Tenant Content Pipeline",
        description="Draft then edit one tenant-specific message.",
        db=db,
        steps=[
            Step(name="draft", agent=drafter),
            Step(name="edit", agent=editor),
        ],
        add_workflow_history_to_steps=True,
    )


workflow_factory = WorkflowFactory(
    id="tenant-content-pipeline",
    name="Tenant Content Pipeline Factory",
    description="Builds a fresh draft-and-edit Workflow per request.",
    db=db,
    factory=build_content_pipeline,
)

agent_os = AgentOS(
    id="workflow-factory-os",
    description="AgentOS resolving a WorkflowFactory per request.",
    workflows=[workflow_factory],
)
app = agent_os.get_app()

if __name__ == "__main__":
    agent_os.serve(app=app, host="127.0.0.1")
