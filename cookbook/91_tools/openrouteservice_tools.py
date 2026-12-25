"""Compare routed distances by car or bicycle, or build a three-city matrix."""

from argparse import ArgumentParser
from os import getenv

from agno.agent import Agent

if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["drive", "cycle", "matrix"], default="drive")
    args = parser.parse_args()
    for name in ["OPENAI_API_KEY", "ORS_API_KEY"]:
        if not getenv(name):
            parser.error(f"Set {name} before running this example.")

    from agno.tools.openrouteservice import OpenRouteServiceTools

    routes = OpenRouteServiceTools()

    def read_route() -> dict:
        """Look up a Berlin to Amsterdam route or a driving matrix including Paris."""
        if args.mode == "matrix":
            data = routes.get_distance_matrix(["Berlin", "Amsterdam", "Paris"])
        else:
            profile = "cycling-regular" if args.mode == "cycle" else "driving-car"
            data = routes.get_directions("Berlin", "Amsterdam", profile=profile)
        if "error" in data:
            raise RuntimeError("Check the route and OpenRouteService access.")
        return data

    agent = Agent(
        model="openai:gpt-6.1-terra",
        tools=[read_route],
        tool_call_limit=1,
        instructions="""\
Call the routing tool once. Name the resolved locations and travel profile.
Use the returned distances in kilometers and convert seconds to hours and minutes.
For a matrix, show both directions. Mark missing routes as unavailable.
""",
    )
    result = agent.run(
        f"Show me distances and travel times for the {args.mode} example."
    )
    result.raise_for_status()
    if not result.tools:
        raise RuntimeError("The agent skipped OpenRouteService.")
    for call in result.tools:
        if call.tool_call_error or not call.result:
            raise RuntimeError("Check the chosen profile and API access.")
    print(result.content)
