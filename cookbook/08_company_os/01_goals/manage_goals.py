"""Find one person's Goals, archive a Goal and bring it back."""

from tempfile import TemporaryDirectory

from agno.company import CompanyManager
from agno.db.sqlite import SqliteDb

if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        db = SqliteDb(db_file=f"{directory}/goals.db")
        manager = CompanyManager(db)

        docs = manager.create(
            name="Documentation",
            objective="Keep the installation guide current.",
            user_id="alice",
        )
        manager.create(
            name="Support", objective="Answer new issues daily.", user_id="bob"
        )

        goals, _ = manager.list()
        print("All goals:", [goal["name"] for goal in goals])
        owned, _ = manager.list(user_id="alice")
        print("Alice's goals:", [goal["name"] for goal in owned])

        manager.delete(docs["id"], user_id="alice")
        remaining, _ = manager.list()
        print("After archiving:", [goal["name"] for goal in remaining])

        archived = manager.get(docs["id"], user_id="alice", include_deleted=True)
        if archived:
            print("Still available in the archive:", archived["name"])
            manager.restore(archived["id"], user_id="alice")

        restored, _ = manager.list()
        print("After restoring:", [goal["name"] for goal in restored])
        db.close()
