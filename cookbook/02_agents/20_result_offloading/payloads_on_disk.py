"""Store a shipping manifest on disk while keeping its index in SQLite."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem
from agno.fs.local import LocalFileSystem
from agno.offload import ResultStore

MANIFEST = "\n".join(
    f"{i:05d},container-{i % 211},{(i * 7) % 1000}kg,{'cold' if i % 3 == 0 else 'dry'}"
    for i in range(1, 1201)
)


def load_shipping_manifest() -> str:
    """Load the full shipping manifest as CSV.

    Returns:
        str: id,container,weight,storage per line.
    """
    return MANIFEST


def show_files(directory: Path) -> None:
    files = [
        path.relative_to(directory) for path in directory.rglob("*") if path.is_file()
    ]
    print("Payload files", files)


def main(directory: Path) -> None:
    db = SqliteDb(db_url="sqlite:///:memory:")
    storage = FileSystem(backend=LocalFileSystem(root=str(directory)))
    agent = Agent(
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[load_shipping_manifest],
        offload_tool_results=ResultStore(fs=storage),
    )
    session_id = "shipping"
    output = agent.run(
        "Load the shipping manifest. Use search_result to check whether shipment 00942 needs cold storage.",
        session_id=session_id,
    )
    output.raise_for_status()
    print(output.content)
    rows = db.get_tool_results_for_session(session_id)
    if not rows:
        raise RuntimeError("The manifest was not stored. Check the tool call.")
    print("Index rows", len(rows))
    show_files(directory)

    db.delete_session(session_id=session_id)
    print(
        "Index rows after deleting the session",
        len(db.get_tool_results_for_session(session_id)),
    )
    show_files(directory)


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        main(Path(directory))
