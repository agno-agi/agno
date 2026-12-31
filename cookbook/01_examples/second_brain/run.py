"""Save a project decision and ask about it from a new session."""

from uuid import uuid4

from second_brain import notes, second_brain

if __name__ == "__main__":
    capture = second_brain.run(
        "Remember this in notes/quill.md. Quill is a Postgres-backed job queue. "
        "We chose advisory locks because our workers are long-lived.",
        session_id=f"capture-{uuid4().hex}",
    )
    capture.raise_for_status()
    print(capture.content)

    note = notes.read("notes/quill.md")
    if not note:
        raise SystemExit("No project note was saved at notes/quill.md.")

    print("\nNew session")
    recall = second_brain.run(
        "Which locking strategy did we choose for Quill, and why?",
        session_id=f"recall-{uuid4().hex}",
    )
    recall.raise_for_status()
    print(recall.content)
    print("\nSaved project note", note, sep="\n")
