"""Restore Claude and Codex configurations and resolve a sandbox by ID without running code."""

from argparse import ArgumentParser
from os import getenv

from agno.agent import get_agent_by_id
from agno.agents.claude import ClaudeAgent
from agno.agents.codex import CodexAgent
from agno.db.postgres import PostgresDb
from agno.db.sqlite import SqliteDb
from agno.registry import Registry
from agno.sandbox.docker import DockerSandbox

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sandbox",
        action="store_true",
        help="Also save a sandbox reference in local PostgreSQL.",
    )
    args = parser.parse_args()
    db = SqliteDb(db_file="tmp/external_agents.db", id="external_agents-db")

    registry = Registry(dbs=[db])

    claude_coder = ClaudeAgent(
        id="claude-coder",
        name="Claude Coder",
        description="Reviews code with Claude Code",
        model="claude-sonnet-4-6",
        permission_mode="plan",
        allowed_tools=["Read", "Grep", "Glob"],
        max_turns=10,
        db=db,
    )

    codex_coder = CodexAgent(
        id="codex-coder",
        name="Codex Coder",
        description="Reviews code with Codex",
        sandbox_mode="read-only",
        reasoning_effort="medium",
        db=db,
    )

    for agent in (claude_coder, codex_coder):
        version = agent.save()
        if version is None:
            raise RuntimeError("Could not save the component.")
        print(f"Saved {agent.id} as version {version}")

    # get_agent_by_id rebuilds the adapter the stored config names.
    loaded = get_agent_by_id(db=db, id="claude-coder", registry=registry, strict=True)
    if loaded is None:
        raise RuntimeError("Could not load the Claude agent.")
    print(f"Loaded {type(loaded).__name__} {loaded.id} (sdk={loaded.sdk})")

    # An adapter's own load() refuses a config stored for another adapter.
    codex = CodexAgent.load("codex-coder", db=db, registry=registry, strict=True)
    if codex is None:
        raise RuntimeError("Could not load the Codex agent.")
    print(
        f"Loaded {type(codex).__name__} {codex.id} with sandbox_mode={codex.sandbox_mode}"
    )

    if args.sandbox:
        # Store the sandbox ID in PostgreSQL and keep its clients outside the database.
        postgres = PostgresDb(
            db_url=getenv(
                "COMPONENTS_DB_URL", "postgresql+psycopg://ai:ai@localhost:5532/ai"
            ),
            id="sandbox-db",
        )
        sandbox = DockerSandbox(
            "agno-sandbox:local", id="docker-local", network="isolated"
        )
        sandbox_registry = Registry(dbs=[postgres], sandboxes=[sandbox])
        sandboxed_coder = ClaudeAgent(
            id="sandboxed-coder",
            name="Sandboxed Coder",
            permission_mode="plan",
            db=postgres,
            sandbox=sandbox,
        )
        version = sandboxed_coder.save()
        if version is None:
            raise RuntimeError("Could not save the sandboxed agent.")
        sandboxed = get_agent_by_id(
            db=postgres,
            id="sandboxed-coder",
            version=version,
            registry=sandbox_registry,
            strict=True,
        )
        if sandboxed is None:
            raise RuntimeError("Could not load the sandboxed agent.")
        print(f"Loaded {sandboxed.id} with sandbox id {sandboxed.sandbox.id}")
