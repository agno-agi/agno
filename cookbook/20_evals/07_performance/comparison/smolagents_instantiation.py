"""Measure smolagents agent construction with a local weather tool and no model requests."""

from agno.eval.performance import PerformanceEval
from smolagents import InferenceClientModel, Tool, ToolCallingAgent


class WeatherTool(Tool):
    name = "weather_tool"
    description = "Return sample weather for New York or San Francisco."
    inputs = {
        "city": {
            "type": "string",
            "description": "The city to look up",
        }
    }
    output_type = "string"

    def forward(self, city: str):
        """Return sample weather for New York or San Francisco."""
        if city == "nyc":
            return "It might be cloudy in nyc"
        elif city == "sf":
            return "It's always sunny in sf"
        else:
            raise ValueError("Choose nyc or sf.")


def instantiate_agent():
    return ToolCallingAgent(
        tools=[WeatherTool()],
        model=InferenceClientModel(model_id="meta-llama/Llama-3.3-70B-Instruct"),
    )


smolagents_instantiation = PerformanceEval(
    func=instantiate_agent, num_iterations=10, warmup_runs=1, telemetry=False
)

if __name__ == "__main__":
    smolagents_instantiation.run(print_summary=True)
