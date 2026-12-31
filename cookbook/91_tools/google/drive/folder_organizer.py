"""List root folders or explore one parent by ID."""

import json
import re
from argparse import ArgumentParser
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    from agno.tools.google.drive import GoogleDriveTools

    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--parent", default="root")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", args.parent):
        parser.error("Pass a folder ID.")
    query = (
        f"'{args.parent}' in parents and mimeType='application/vnd.google-apps.folder'"
    )
    with TemporaryDirectory() as folder:
        drive = GoogleDriveTools(
            include_tools=["list_files"],
            scopes=["https://www.googleapis.com/auth/drive.readonly"],
            token_path=f"{folder}/google.json",
            oauth_port=0,
        )
        page = json.loads(drive.list_files(query=query, page_size=10))
        if "error" in page:
            raise SystemExit(page["error"])
    print("Parent:", args.parent)
    for entry in page["files"]:
        print("  ", entry["name"], entry["id"])
    if not page["files"]:
        print("No subfolders found.")
    if page["nextPageToken"]:
        print("More folders are available.")
