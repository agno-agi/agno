"""Look up a number you control without sending a message or starting a call."""

from os import environ

if __name__ == "__main__":
    for key in ["PLIVO_AUTH_ID", "PLIVO_AUTH_TOKEN", "PLIVO_LOOKUP_NUMBER"]:
        if not environ.get(key):
            raise SystemExit(f"Set {key} before running this example.")

    from agno.tools.plivo import PlivoTools

    tools = PlivoTools(include_tools=["lookup_number"])
    details = tools.lookup_number(environ["PLIVO_LOOKUP_NUMBER"])
    if "error" in details:
        raise SystemExit(details["error"])
    print("Country:", details.get("country"))
    print("Carrier:", details.get("carrier"))
