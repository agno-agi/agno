"""Preview a reminder, then send the same text through Gmail with --send."""

from argparse import ArgumentParser
from os import environ

from agno.tools.email import EmailTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--send", action="store_true", help="Send one real email")
    args = parser.parse_args()

    subject = "Workshop reminder"
    body = "Please bring your laptop to the workshop on Friday at 10 am."
    print(f"To: {environ.get('RECEIVER_EMAIL') or '(set RECEIVER_EMAIL)'}")
    print(f"Subject: {subject}\n\n{body}")

    if args.send:
        email = EmailTools(
            receiver_email=environ["RECEIVER_EMAIL"],
            sender_name=environ["SENDER_NAME"],
            sender_email=environ["SENDER_EMAIL"],
            sender_passkey=environ["GMAIL_APP_PASSWORD"],
        )
        result = email.email_user(subject=subject, body=body)
        if result.startswith("error:"):
            raise SystemExit(result)
        print(result)
    else:
        print("\nPreview only. Use --send to deliver this reminder.")
