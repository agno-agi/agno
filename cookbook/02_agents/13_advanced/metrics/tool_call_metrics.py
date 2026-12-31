"""Compare model usage with tool timings for two local inventory lookups."""

from agno.agent import Agent


def units_available(product: str) -> int:
    """Return the available quantity in the sample inventory."""
    return {"notebooks": 8, "folders": 21}.get(product.lower(), 0)


agent = Agent(
    model="openai:gpt-6.1-terra",
    tools=[units_available],
    instructions="Call units_available once for each product. Report both counts.",
)

if __name__ == "__main__":
    response = agent.run("How many notebooks and folders do we have?")
    response.raise_for_status()
    print(response.content)
    for call in response.tools or []:
        if call.metrics:
            print(call.tool_name, call.tool_args, "seconds", call.metrics.duration)
    if response.metrics:
        print("Run tokens", response.metrics.total_tokens)
        for role, models in (response.metrics.details or {}).items():
            for model in models:
                print(role, model.id, "tokens", model.total_tokens)
