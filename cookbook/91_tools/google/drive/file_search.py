"""Turn Drive search results into typed PDF records without downloading files."""

import json
from tempfile import TemporaryDirectory

from pydantic import BaseModel


class FileInfo(BaseModel):
    id: str
    name: str
    mimeType: str
    modifiedTime: str | None = None
    webViewLink: str | None = None
    description: str | None = None
    parents: list[str] | None = None
    owners: list[dict] | None = None


class FileSearchResult(BaseModel):
    query: str
    files: list[FileInfo]
    count: int
    incompleteSearch: bool
    nextPageToken: str | None


if __name__ == "__main__":
    from agno.tools.google.drive import GoogleDriveTools

    with TemporaryDirectory() as folder:
        drive = GoogleDriveTools(
            include_tools=["search_files"],
            scopes=["https://www.googleapis.com/auth/drive.readonly"],
            token_path=f"{folder}/google.json",
            oauth_port=0,
        )
        page = json.loads(
            drive.search_files(query="mimeType='application/pdf'", max_results=10)
        )
        if "error" in page:
            raise SystemExit(page["error"])
    matches = FileSearchResult.model_validate(page)
    print(matches.model_dump_json(indent=2))
    if matches.incompleteSearch or matches.nextPageToken:
        print("This is a partial result.")
