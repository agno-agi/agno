"""List five recent Drive files or restrict the list to Google Sheets."""

import json
from argparse import ArgumentParser
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    from agno.tools.google.drive import GoogleDriveTools

    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--sheets", action="store_true")
    args = parser.parse_args()
    query = (
        "mimeType='application/vnd.google-apps.spreadsheet'" if args.sheets else None
    )
    with TemporaryDirectory() as folder:
        drive = GoogleDriveTools(
            include_tools=["list_files"],
            scopes=["https://www.googleapis.com/auth/drive.readonly"],
            token_path=f"{folder}/google.json",
            oauth_port=0,
        )
        page = json.loads(drive.list_files(query=query, page_size=5))
        if "error" in page:
            raise SystemExit(page["error"])
    if not page["files"]:
        print("No matching files.")
    for item in page["files"]:
        print(item["name"], item["mimeType"], item["id"], item.get("modifiedTime", ""))
