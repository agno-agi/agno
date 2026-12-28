"""Preview an approved WhatsApp template or send it to a registered test recipient."""

import json
from argparse import ArgumentParser
from os import getenv

from agno.agent import Agent
from agno.tools import tool
from agno.tools.whatsapp import WhatsAppTools

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--send",
        action="store_true",
        help="Send the template to WHATSAPP_RECIPIENT_WAID.",
    )
    args = parser.parse_args()

    recipient = getenv("WHATSAPP_RECIPIENT_WAID", "")
    if not args.send:
        print(
            f"Preview: hello_world (en_US) to {recipient or 'WHATSAPP_RECIPIENT_WAID'}."
        )
        print("Check the recipient, then use --send to send the template.")
    else:
        if not recipient.isascii() or not recipient.isdigit():
            parser.error(
                "Set WHATSAPP_RECIPIENT_WAID to your test recipient's digits, including country code."
            )
        if not getenv("WHATSAPP_ACCESS_TOKEN") or not getenv(
            "WHATSAPP_PHONE_NUMBER_ID"
        ):
            parser.error("Set WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID.")
        if not getenv("GOOGLE_API_KEY"):
            parser.error("Set GOOGLE_API_KEY to use Gemini.")

        from agno.models.google import Gemini

        whatsapp = WhatsAppTools(enable_send_text_message=False)

        @tool(stop_after_tool_call=True)
        def send_greeting() -> str:
            """Send the approved English greeting to the registered test recipient."""
            response = whatsapp.send_template_message(
                template_name="hello_world", language_code="en_US", recipient=recipient
            )
            message_id = json.loads(response).get("message_id")
            if not message_id or message_id == "unknown":
                raise RuntimeError("WhatsApp returned no message ID.")
            return f"WhatsApp accepted the template with ID {message_id}."

        agent = Agent(
            model=Gemini(id="gemini-3.5-flash"),
            tools=[send_greeting],
            tool_call_limit=1,
        )
        result = agent.run("Call send_greeting once.")
        result.raise_for_status()
        if not result.tools or result.tools[0].tool_call_error:
            raise RuntimeError("Check the message in WhatsApp Manager before retrying.")
        print(result.tools[0].result)
