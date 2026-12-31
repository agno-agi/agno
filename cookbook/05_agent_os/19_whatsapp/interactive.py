"""
Send WhatsApp-Native Interactive Messages
=========================================

Give an Agent focused WhatsApp tools for reply buttons, lists, location pins,
and reactions. The interface supplies the sender and message ID. A tool
hook keeps interactive replies in that conversation.

Prerequisites: OPENAI_API_KEY and the four WHATSAPP_* credentials in README.md
Run: .venvs/demo/bin/python cookbook/05_agent_os/19_whatsapp/interactive.py
Try: Ask for a museum near a public landmark, then choose a reply button.
"""

from os import getenv
from typing import Any, Callable

from agno.agent import Agent
from agno.db.sqlite import SqliteDb
from agno.os import AgentOS
from agno.run import RunContext
from fastapi import FastAPI


def reply_to_sender(
    function_name: str,
    func: Callable[..., Any],
    args: dict[str, Any],
    run_context: RunContext,
) -> Any:
    """Use the sender and message from the webhook for every WhatsApp action."""
    if function_name.startswith("send_"):
        context = run_context.dependencies or {}
        sender = context.get("User's WhatsApp number")
        message = context.get("Incoming WhatsApp message ID")
        if not sender or not message:
            raise ValueError("A WhatsApp message is required to reply.")
        args["recipient"] = sender
        if function_name == "send_reaction":
            args["message_id"] = message
    return func(**args)


def app() -> FastAPI:
    from agno.os.interfaces.whatsapp import Whatsapp
    from agno.tools.websearch import WebSearchTools
    from agno.tools.whatsapp import WhatsAppTools

    for name in (
        "WHATSAPP_ACCESS_TOKEN",
        "WHATSAPP_PHONE_NUMBER_ID",
        "WHATSAPP_VERIFY_TOKEN",
        "WHATSAPP_APP_SECRET",
    ):
        if not getenv(name, "").strip():
            raise ValueError(f"Set {name} before starting the WhatsApp server.")

    db = SqliteDb(
        id="whatsapp-interactive-db",
        db_file="tmp/whatsapp_interactive.db",
    )

    whatsapp_tools = WhatsAppTools(
        version="v25.0",
        enable_send_text_message=False,
        enable_send_template_message=False,
        enable_send_reply_buttons=True,
        enable_send_list_message=True,
        enable_send_location=True,
        enable_send_reaction=True,
    )

    concierge = Agent(
        id="whatsapp-concierge",
        name="WhatsApp Concierge",
        model="openai:gpt-6.1-terra",
        db=db,
        tools=[whatsapp_tools, WebSearchTools()],
        tool_hooks=[reply_to_sender],
        add_history_to_context=True,
        num_history_runs=5,
        instructions="""\
Help the user choose a restaurant, activity or attraction.
Offer one to three reply buttons, then narrow the choice with a list.
Read the selected button title or the list item's title and description.
Search by place name only. Keep phone numbers and message IDs out of searches.
Send the chosen place as a location pin and react to the incoming message.
Keep the final text short and avoid repeating an interactive message.
""",
    )

    agent_os = AgentOS(
        id="whatsapp-interactive-os",
        description="An AgentOS using WhatsApp-native interactive message tools.",
        agents=[concierge],
        interfaces=[
            Whatsapp(
                agent=concierge,
                send_user_number_to_context=True,
            )
        ],
    )
    return agent_os.get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, factory=True, host="127.0.0.1", port=7777)
