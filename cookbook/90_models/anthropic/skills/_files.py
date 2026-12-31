"""Save documents returned by a Claude skill in a fresh local directory."""

from pathlib import Path
from tempfile import mkdtemp
from typing import Any, Optional


def _file_ids(data: dict[str, Any]) -> list[str]:
    """Keep generated file IDs from Bash and Python execution results."""
    ids = []

    def add(file_id: Any) -> None:
        if isinstance(file_id, str) and file_id and file_id not in ids:
            ids.append(file_id)

    def collect(block: Any) -> None:
        if isinstance(block, list):
            for item in block:
                collect(item)
        elif isinstance(block, dict):
            if block.get("type") in {
                "code_execution_output",
                "bash_code_execution_output",
            }:
                add(block.get("file_id"))
            collect(block.get("content"))

    for file_id in data.get("file_ids", []):
        add(file_id)
    collect(data.get("server_tool_blocks"))
    return ids


def download_skill_files(provider_data: Optional[dict[str, Any]]) -> None:
    """Download only generated documents, without trusting remote filenames."""
    from anthropic import Anthropic

    ids = _file_ids(provider_data or {})
    if not ids:
        raise RuntimeError("Claude returned no generated files. Try a shorter task.")

    with Anthropic() as client:
        directory = None
        for number, file_id in enumerate(ids, start=1):
            metadata = client.beta.files.retrieve_metadata(file_id=file_id)
            extension = Path(metadata.filename).suffix.lower()
            if extension not in {".pptx", ".docx", ".xlsx", ".pdf"}:
                continue

            data = client.beta.files.download(file_id=file_id).read()
            if not data:
                raise RuntimeError("Claude returned an empty document.")

            if directory is None:
                directory = Path(mkdtemp(prefix="claude-skills-", dir="."))
            target = directory / f"document-{number}{extension}"
            with target.open("xb") as file:
                file.write(data)
            print(f"Saved {target}")

        if directory is None:
            raise RuntimeError(
                "Claude returned files, but none were supported documents."
            )
