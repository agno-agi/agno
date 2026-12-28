"""Track which links a news digest has already covered, using SQLite."""

from uuid import uuid4

from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem
from rich.pretty import pprint

if __name__ == "__main__":
    db_file = f"tmp/filesystem/links_{uuid4().hex}.db"
    print("SQLite file:", db_file)
    fs = FileSystem(SqliteDb(db_file=db_file))

    fs.write("notes/config.md", "focus: AI infrastructure\naudience: engineers\n")
    print(fs.read("notes/config.md"))

    log = "seen/links.txt"
    fs.append(log, "https://example.com/a\nhttps://example.com/b\n")

    # Search the directory where we record links. Each line is one exact URL.
    incoming = ["https://example.com/a", "https://example.com/c"]
    result = fs.contains(incoming, directory="seen")
    pprint({"found": result.found, "missing": result.missing})

    if result.missing:
        fs.append(log, "\n".join(result.missing) + "\n", unique=True)

    print("Links after updating the digest:")
    print(fs.read(log))
    print("Still missing:", fs.contains(incoming, directory="seen").missing)

    usage = fs.usage()
    pprint({"paths": [file.path for file in fs.list()], "bytes": usage.total_bytes})
