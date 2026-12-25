"""Store notes and check exact lines using plain Python, without a model."""

from uuid import uuid4

from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem
from rich.pretty import pprint

if __name__ == "__main__":
    db_file = f"tmp/agent_fs_standalone_{uuid4().hex}.db"
    print("SQLite file:", db_file)

    fs = FileSystem(SqliteDb(db_file=db_file))

    fs.write("notes/config.md", "focus: AI infrastructure\naudience: engineers\n")
    fs.append("seen/2026-07-24.md", "https://example.com/a\nhttps://example.com/b\n")

    print("read back the config:")
    print(fs.read("notes/config.md"))

    print("which of these records are already stored?")
    # contains() only looks inside the directory you give it. Point it at the
    # same one the appends wrote to (seen/). A mismatched directory returns
    # everything as missing, which looks just like an empty store.
    result = fs.contains(
        ["https://example.com/a", "https://example.com/c"], directory="seen"
    )
    pprint({"found": result.found, "missing": result.missing})

    print("record the missing one, then check again:")
    fs.append("seen/2026-07-24.md", "https://example.com/c\n")
    result = fs.contains(["https://example.com/c"], directory="seen")
    pprint({"found": result.found, "missing": result.missing})

    print("files and usage:")
    pprint([m.path for m in fs.list()])
    usage = fs.usage()
    pprint({"files": usage.file_count, "bytes": usage.total_bytes})
