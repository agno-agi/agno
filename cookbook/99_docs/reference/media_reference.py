"""Save a note locally and use its serialized reference to find the bytes again."""

from tempfile import TemporaryDirectory

from agno.media.reference import MediaReference
from agno.media.storage import LocalMediaStorage

if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        store = LocalMediaStorage(base_path=folder)
        note = b"The library opens at nine."
        details = {"source": "front desk"}
        key = store.upload("hours", note, filename="hours.txt", metadata=details)
        reference = MediaReference(
            media_id="hours",
            storage_backend=store.backend_name,
            bucket=store.bucket,
            storage_key=key,
            media_type="file",
            filename="hours.txt",
            size=len(note),
            metadata=details,
        )
        record = reference.to_dict()
        print("Stored reference:", record)

        restored = MediaReference.from_dict(record)
        print("File contents:", store.download(restored.storage_key).decode())
