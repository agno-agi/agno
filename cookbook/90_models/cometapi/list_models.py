"""List model IDs returned by the CometAPI adapter."""

from os import environ

if __name__ == "__main__":
    from agno.models.cometapi import CometAPI

    gateway = CometAPI(api_key=environ["COMETAPI_KEY"])
    models = gateway.get_available_models()
    if not models:
        raise SystemExit(
            "No model IDs returned. Check your key, connection and the gateway response format."
        )
    for model_id in models:
        print(model_id)
