"""Save a company description and see what happens to a stale edit."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agno.db.sqlite import SqliteDb


def edit_company(db: SqliteDb) -> None:
    original = db.initialize_company("Acme")
    print("Initial name:", original["name"])

    saved = db.update_company(
        original["updated_at"], description="We build warehouse robots."
    )
    if saved is None:
        raise RuntimeError("Reload the company before trying to save again.")

    # A second editor still has the version from before the save.
    stale = db.update_company(original["updated_at"], description="Older draft")
    if stale is None:
        print("The older draft was rejected.")

    current = db.initialize_company("Deployment default")
    print("After startup:", current["name"], current["description"])


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        db = SqliteDb(db_file=str(Path(directory) / "company.db"))
        try:
            edit_company(db)
        finally:
            db.close()
