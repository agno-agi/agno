"""Save an agent and restore its callable tool and response schema by name."""

from agno.agent import Agent, get_agent_by_id
from agno.db.sqlite import SqliteDb
from agno.registry import Registry
from pydantic import BaseModel


class Inventory(BaseModel):
    item: str
    units: int


def units_in_stock(item: str) -> int:
    """Read the sample inventory."""
    return {"notebook": 8, "marker": 12}.get(item, 0)


if __name__ == "__main__":
    db = SqliteDb(db_file="tmp/registry.db", id="registry-db")
    agent = Agent(
        id="registry-agent",
        name="Inventory Agent",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[units_in_stock],
        output_schema=Inventory,
    )
    version = agent.save()
    if version is None:
        raise RuntimeError("Could not save the agent.")

    registry = Registry(dbs=[db], tools=[units_in_stock], schemas=[Inventory])
    loaded = get_agent_by_id(
        db=db, id="registry-agent", version=version, registry=registry, strict=True
    )
    if loaded is None:
        raise RuntimeError("Could not reload the inventory agent.")

    tool = loaded.tools[0]
    inventory = loaded.output_schema(item="notebook", units=tool.entrypoint("notebook"))
    print(f"Loaded {loaded.name} version {version}")
    print(inventory.model_dump_json())
