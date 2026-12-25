"""Serve a sample ticket, its order and a retry-safe note tool over MCP."""

import sqlite3
from contextlib import closing
from pathlib import Path

from mcp.server.mcpserver import MCPServer

mcp = MCPServer("support")


@mcp.tool()
def get_ticket(ticket_id: str) -> dict:
    """Look up the customer's question and order number."""
    if ticket_id != "T-100":
        raise ValueError("Unknown ticket")
    return {
        "ticket_id": ticket_id,
        "order_id": "O-100",
        "question": "Where is my order?",
    }


@mcp.tool()
def get_order(order_id: str) -> dict:
    """Look up the delivery estimate for an order."""
    if order_id != "O-100":
        raise ValueError("Unknown order")
    return {"order_id": order_id, "status": "shipped", "delivery": "tomorrow"}


@mcp.tool()
def save_note(operation_id: str, ticket_id: str, note: str) -> dict:
    """Save one note per operation ID. Retry with the same ID and text."""
    if ticket_id != "T-100":
        raise ValueError("Unknown ticket")
    if not operation_id.strip() or not note.strip():
        raise ValueError("Supply an operation ID and a note")

    Path("data").mkdir(exist_ok=True)
    with closing(sqlite3.connect("data/support-tools.db")) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS notes "
            "(operation_id TEXT PRIMARY KEY, ticket_id TEXT, note TEXT)"
        )
        db.execute(
            "INSERT INTO notes VALUES (?, ?, ?) ON CONFLICT(operation_id) DO NOTHING",
            (operation_id, ticket_id, note),
        )
        saved = db.execute(
            "SELECT ticket_id, note FROM notes WHERE operation_id = ?", (operation_id,)
        ).fetchone()
        if saved != (ticket_id, note):
            raise ValueError("Operation ID already used with different arguments")
    return {"operation_id": operation_id, "ticket_id": ticket_id, "note": note}


if __name__ == "__main__":
    mcp.run(transport="streamable-http", host="127.0.0.1", port=8001)
