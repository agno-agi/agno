"""Save a project decision and ask about it from a new session."""

from uuid import uuid4

from second_brain import notes, second_brain

if __name__ == "__main__":
    second_brain.print_response(
        "Remember this in notes/quill.md. Quill is a Postgres-backed job queue. "
        "We chose advisory locks because our workers are long-lived.",
        session_id=f"capture-{uuid4().hex}",
        stream=True,
    )

    print("\nNew session")
    second_brain.print_response(
        "Which locking strategy did we choose for Quill, and why?",
        session_id=f"recall-{uuid4().hex}",
        stream=True,
    )

    print("\nSaved project notes")
    for note in notes.list():
        if note.path == "notes/quill.md":
            print(notes.read(note.path))
