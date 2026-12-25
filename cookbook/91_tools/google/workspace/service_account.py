"""Read Gmail and Calendar with an explicitly delegated service account."""

import json
import os
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    from agno.tools.google.auth import AuthConfig
    from agno.tools.google.calendar import GoogleCalendarTools
    from agno.tools.google.gmail import GmailTools

    key = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE")
    user = os.getenv("GOOGLE_DELEGATED_USER")
    if not key or not user:
        raise SystemExit(
            "Set GOOGLE_SERVICE_ACCOUNT_FILE and GOOGLE_DELEGATED_USER first."
        )
    with TemporaryDirectory() as folder:
        auth = AuthConfig(
            service_account_path=key, delegated_user=user, interactive=False
        )
        calendar = GoogleCalendarTools(
            include_tools=["list_events"],
            scopes=["https://www.googleapis.com/auth/calendar.readonly"],
            token_path=f"{folder}/c.json",
            oauth_port=0,
            auth=auth,
        )
        mail = GmailTools(
            include_tools=["get_latest_emails"],
            scopes=["https://www.googleapis.com/auth/gmail.readonly"],
            token_path=f"{folder}/g.json",
            oauth_port=0,
            auth=auth,
        )

        events = json.loads(calendar.list_events(limit=5))
        if "error" in events:
            raise SystemExit(events["error"])
        messages = json.loads(mail.get_latest_emails(count=5))
        if "error" in messages:
            raise SystemExit(messages["error"])

    records = {
        "agenda": [e.get("summary", "Busy") for e in events["events"]],
        "subjects": [m.get("subject") for m in messages["emails"]],
    }
    print(json.dumps(records, indent=2))
