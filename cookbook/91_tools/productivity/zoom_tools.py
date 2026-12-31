"""Read one page of scheduled Zoom meetings for a specific user."""

import json
from os import environ

if __name__ == "__main__":
    for key in [
        "ZOOM_ACCOUNT_ID",
        "ZOOM_CLIENT_ID",
        "ZOOM_CLIENT_SECRET",
        "ZOOM_USER_ID",
    ]:
        if not environ.get(key):
            raise SystemExit(f"Set {key} before running this example.")

    from agno.tools.zoom import ZoomTools

    user_id = environ["ZOOM_USER_ID"]
    if user_id == "me":
        raise SystemExit("Use a Zoom user ID or email with Server-to-Server OAuth.")

    tools = ZoomTools(include_tools=["list_meetings"])
    page = json.loads(tools.list_meetings(user_id=user_id))
    if "error" in page:
        raise SystemExit(page["error"])

    meetings = page["meetings"]
    print(f"Showing {len(meetings)} of {page['total_records']} scheduled meetings.")
    for meeting in meetings:
        print(
            meeting.get("start_time", "No start time"), meeting.get("topic", "Untitled")
        )
