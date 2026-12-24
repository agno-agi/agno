"""Argument types of the Photon tools: the platform names and the channel-only options."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

Platform = Literal["imessage", "sms", "whatsapp", "whatsapp_business", "email", "telegram"]


class EmailOptions(BaseModel):
    """Options that only apply when the space is an email thread."""

    subject: str | None = Field(default=None, description="Subject line. Defaults to the thread subject.")
    cc: list[str] | None = Field(default=None, description="Email addresses to copy.")
    bcc: list[str] | None = Field(default=None, description="Email addresses to blind copy.")
    reply_to: list[str] | None = Field(default=None, description="Addresses that replies should go to.")

    def to_api(self) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if self.subject is not None:
            body["subject"] = self.subject
        for field, key in (("cc", "cc"), ("bcc", "bcc"), ("reply_to", "replyTo")):
            addresses = getattr(self, field)
            if addresses:
                body[key] = [{"address": address} for address in addresses]
        return body


class TelegramOptions(BaseModel):
    """Options that only apply when the space is a Telegram chat."""

    rich_message: bool | None = Field(
        default=None, description="Render text as a rich message. Not accepted together with attachments."
    )
    send_as: Literal["file"] | None = Field(default=None, description='Use "file" to send images uncompressed.')

    def to_api(self) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if self.rich_message is not None:
            body["richMessage"] = self.rich_message
        if self.send_as is not None:
            body["sendAs"] = self.send_as
        return body
