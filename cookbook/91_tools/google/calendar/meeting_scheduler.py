"""Check the next working day for a shared half hour before creating an event."""

import json
from argparse import ArgumentParser
from datetime import date, timedelta
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    from agno.tools.google.calendar import GoogleCalendarTools

    parser = ArgumentParser(description=__doc__)
    parser.add_argument(
        "--guest",
        action="append",
        default=[],
        help="Repeat for each guest calendar you may inspect.",
    )
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    day = date.today() + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    with TemporaryDirectory() as folder:
        calendar = GoogleCalendarTools(
            include_tools=["find_available_slots", "check_availability"],
            scopes=["https://www.googleapis.com/auth/calendar.readonly"],
            token_path=f"{folder}/google.json",
            oauth_port=0,
        )
        page = json.loads(
            calendar.find_available_slots(
                start_date=day.isoformat(),
                end_date=day.isoformat(),
                duration_minutes=30,
            )
        )
        if "error" in page:
            raise SystemExit(page["error"])
        choices = []
        for slot in page["available_slots"][:6]:
            result = json.loads(
                calendar.check_availability(
                    start_date=slot["start"],
                    end_date=slot["end"],
                    attendee_emails=["me", *args.guest],
                )
            )
            if "error" in result:
                raise SystemExit(result["error"])
            if all(item["is_free"] for item in result["availability"].values()):
                choices.append(slot)
                if len(choices) == 3:
                    break
        if not choices:
            raise SystemExit("No shared slot confirmed among the first six candidates.")
        print("Team sync with Meet. Guests:", args.guest)
        print(json.dumps(choices, indent=2))
        if args.create:
            if (
                input("Type CREATE to book the first slot on your primary calendar: ")
                != "CREATE"
            ):
                print("Cancelled.")
                raise SystemExit(0)
            writer = GoogleCalendarTools(
                include_tools=["create_event"],
                token_path=f"{folder}/write.json",
                oauth_port=0,
            )
            event = json.loads(
                writer.create_event(
                    title="Team sync",
                    start_date=choices[0]["start"],
                    end_date=choices[0]["end"],
                    timezone=page["timezone"],
                    attendees=args.guest,
                    add_google_meet_link=True,
                    notify_attendees=False,
                )
            )
            if "error" in event:
                raise SystemExit(event["error"])
            print("Created event:", event["id"])
