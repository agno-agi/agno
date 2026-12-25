"""Write a release note to SQLite, then find it by keyword."""

from agno.db.sqlite import SqliteDb
from agno.fs import FileSystem

if __name__ == "__main__":
    notes = FileSystem(
        db=SqliteDb(db_file="tmp/sdk-notes.db"),
        namespace="notes",
        user_scoped=False,
    )
    path = "releases/api.md"
    if notes.read(path) is None:
        notes.write(path, "The API supports cursor pagination.", overwrite=False)
    print(notes.read(path))

    for match in notes.search("pagination", directory="releases"):
        print(match.path, match.snippet)
