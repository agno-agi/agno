"""Count delivery statuses in up to ten recent Twilio messages."""

from collections import Counter
from os import environ

if __name__ == "__main__":
    for key in ["TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN"]:
        if not environ.get(key):
            raise SystemExit(f"Set {key} before running this example.")

    from agno.tools.twilio import TwilioTools

    tools = TwilioTools(enable_send_sms=False, enable_get_call_details=False)
    messages = tools.list_messages(limit=10)
    if not messages:
        print("No recent messages.")
    elif "error" in messages[0]:
        raise SystemExit("Could not list messages. Check your Twilio account settings.")
    else:
        counts = Counter(message["status"] for message in messages)
        for status, count in counts.most_common():
            print(f"{status}: {count}")
