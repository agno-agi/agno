"""Preview next Tuesday’s product review before creating a calendar event."""

import json
from argparse import ArgumentParser
from datetime import datetime, timedelta
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

if __name__ == "__main__":
    from agno.tools.google.calendar import GoogleCalendarTools

    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--create", action="store_true")
    parser.add_argument(
        "--guest",
        action="append",
        default=[],
        help="Optional attendee email. Repeat for each guest.",
    )
    args = parser.parse_args()
    zone = "America/New_York"
    now = datetime.now(ZoneInfo(zone))
    days = (1 - now.weekday()) % 7 or 7
    start = (now + timedelta(days=days)).replace(
        hour=14, minute=0, second=0, microsecond=0
    )
    event: dict = dict(
        title="Product review",
        start_date=start.isoformat(),
        end_date=(start + timedelta(hours=1)).isoformat(),
        timezone=zone,
        location="Conference Room B",
        description="Review the roadmap and launch timelines.",
        attendees=args.guest,
        add_google_meet_link=True,
        notify_attendees=False,
    )
    print(json.dumps(event, indent=2))
    if not args.create:
        print("Preview only. Pass --create to continue.")
        raise SystemExit(0)
    if input("Type CREATE to add this event to your primary calendar: ") != "CREATE":
        print("Cancelled.")
        raise SystemExit(0)
    with TemporaryDirectory() as folder:
        calendar = GoogleCalendarTools(
            include_tools=["create_event"],
            token_path=f"{folder}/calendar.json",
            oauth_port=0,
        )
        result = json.loads(calendar.create_event(**event))
        if "error" in result:
            raise SystemExit(result["error"])
        print("Created event:", result["id"], result.get("htmlLink", ""))
