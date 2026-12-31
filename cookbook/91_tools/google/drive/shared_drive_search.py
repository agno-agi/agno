"""Search accessible drives for policy documents and flag incomplete results."""

import json
from tempfile import TemporaryDirectory

from pydantic import BaseModel


class DocumentResult(BaseModel):
    file_id: str
    name: str
    owner: str | None
    web_link: str | None


if __name__ == "__main__":
    from agno.tools.google.drive import GoogleDriveTools

    with TemporaryDirectory() as folder:
        drive = GoogleDriveTools(
            include_tools=["search_files"],
            scopes=["https://www.googleapis.com/auth/drive.readonly"],
            token_path=f"{folder}/google.json",
            oauth_port=0,
            corpora="allDrives",
            supports_all_drives=True,
            include_items_from_all_drives=True,
        )
        page = json.loads(
            drive.search_files(
                query="name contains 'policy' and mimeType='application/vnd.google-apps.document'",
                max_results=10,
            )
        )
        if "error" in page:
            raise SystemExit(page["error"])
    print("Policy documents on this page:", page["count"])
    if page["incompleteSearch"]:
        print("Some drives could not be searched.")
    if page["nextPageToken"]:
        print("There are more matches.")
    for item in page["files"]:
        owners = item.get("owners") or []
        doc = DocumentResult(
            file_id=item["id"],
            name=item["name"],
            owner=owners[0].get("emailAddress") if owners else None,
            web_link=item.get("webViewLink"),
        )
        print(doc.model_dump_json(indent=2))
