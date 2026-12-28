"""Build the local AgentOS app and open http://localhost:7777/learnings."""

if __package__:
    from .ops_assistant import create_ops_assistant
else:
    from ops_assistant import create_ops_assistant
from agno.os import AgentOS


def create_app():
    assistant = create_ops_assistant()
    agent_os = AgentOS(
        description="Inspect six learning stores for an operations assistant.",
        agents=[assistant],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(create_app(), host="127.0.0.1", port=7777)
