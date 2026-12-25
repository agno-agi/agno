"""Preview a greeting or send it to one test recipient through Resend."""

from argparse import ArgumentParser
from os import getenv

from agno.agent import Agent
from agno.tools import tool

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--send", metavar="EMAIL", help="Send the greeting to this test address."
    )
    args = parser.parse_args()

    subject = "Hello from Agno"
    body = "<p>Hello, world!</p>"
    if args.send is None:
        print(f"Preview: {subject}\n{body}\nUse --send EMAIL to send this greeting.")
    else:
        if args.send.count("@") != 1 or any(
            c in ",;" or c.isspace() for c in args.send
        ):
            parser.error("Supply a single test email address.")
        sender = getenv("RESEND_FROM_EMAIL")
        if not sender or not getenv("RESEND_API_KEY") or not getenv("OPENAI_API_KEY"):
            parser.error("Set RESEND_FROM_EMAIL, RESEND_API_KEY and OPENAI_API_KEY.")

        from agno.tools.resend import ResendTools

        mail = ResendTools(from_email=sender)

        @tool(stop_after_tool_call=True)
        def send_greeting() -> str:
            """Send the approved greeting to the selected test recipient."""
            status = mail.send_email(to_email=args.send, subject=subject, body=body)
            if status.startswith("Error:"):
                raise RuntimeError("Resend did not confirm the request.")
            return status

        agent = Agent(
            model="openai:gpt-6.1-terra",
            tools=[send_greeting],
            tool_call_limit=1,
        )
        result = agent.run("Call send_greeting once.")
        result.raise_for_status()
        if not result.tools or result.tools[0].tool_call_error:
            raise RuntimeError("Check the request in Resend before retrying.")
        print(result.tools[0].result)
