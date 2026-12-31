"""Check webhook settings before a Telegram example opens its database."""

from os import getenv


def check_telegram_settings() -> None:
    if getenv("APP_ENV", "").lower() == "development":
        raise ValueError("Unset APP_ENV to verify Telegram webhook requests.")
    for key in ("TELEGRAM_TOKEN", "TELEGRAM_WEBHOOK_SECRET_TOKEN"):
        if not getenv(key, "").strip():
            raise ValueError(f"Set {key} before starting the bot.")
